"""Duplicate detection.

Exact duplicates: size -> partial hash (head+mid+tail) -> full BLAKE2b hash.
Only files that survive each stage are read further, so a drive with
hundreds of GB is processed quickly.

Similar photos: 64-bit dHash compared with a BK-tree (Hamming distance) +
anti-chaining medoid grouping & aspect-ratio guard, catching resized,
re-compressed, or burst shots without false mega-clusters.
"""
from __future__ import annotations

import hashlib
import os
import threading
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field

from .categories import COPY_PATTERN
from .resilience import Cancelled, JobControl, ensure_control
from .scanner import FileRecord, ProgressCB

CHUNK = 2 * 1024 * 1024
FAST_DIGEST_LIMIT = 16 * 1024 * 1024
EDGE = 64 * 1024

KEEP_STRATEGIES = [
    ("smart", "Smart best (EXIF, sharpness, name)"),
    ("sharpest", "Sharpest & highest res"),
    ("newest", "Newest file"),
    ("oldest", "Oldest original"),
    ("shortest", "Shortest path & clean name"),
]


@dataclass
class DupGroup:
    kind: str  # "exact" | "similar"
    files: list[FileRecord]
    keep: FileRecord = None  # type: ignore
    remove: set = field(default_factory=set)  # paths marked for removal
    distance: int = 0
    distances: dict[str, int] = field(default_factory=dict)  # path -> Hamming distance from keep

    @property
    def wasted(self) -> int:
        return sum(f.size for f in self.files if f.path in self.remove)

    @property
    def potential(self) -> int:
        if not self.files:
            return 0
        return sum(f.size for f in self.files) - max(f.size for f in self.files)

    @property
    def similarity_pct(self) -> int:
        if self.kind == "exact":
            return 100
        return max(0, min(100, round((1.0 - self.distance / 64.0) * 100)))

    def file_similarity_pct(self, path: str) -> int:
        if self.kind == "exact":
            return 100
        d = self.distances.get(path, self.distance)
        return max(0, min(100, round((1.0 - d / 64.0) * 100)))


def _partial_hash(path: str, size: int, ctrl: JobControl | None = None) -> str | None:
    attempt = 0
    while True:
        if ctrl is not None:
            ctrl.checkpoint(os.path.basename(path))
        try:
            h = hashlib.blake2b(digest_size=16)
            with open(path, "rb") as fh:
                h.update(fh.read(EDGE))
                if size > 2 * EDGE:
                    fh.seek(size // 2)
                    h.update(fh.read(4096))
                    fh.seek(-EDGE, os.SEEK_END)
                    h.update(fh.read(EDGE))
            return h.hexdigest()
        except OSError as e:
            if ctrl is not None and ctrl.handle_io_error(e, path, "Quick-hashing file", attempt=attempt):
                attempt += 1
                continue
            return None


def _full_hash(path: str, size: int = 0, ctrl: JobControl | None = None) -> str | None:
    attempt = 0
    while True:
        if ctrl is not None:
            ctrl.checkpoint(os.path.basename(path))
        try:
            with open(path, "rb") as fh:
                if 0 < size <= FAST_DIGEST_LIMIT and hasattr(hashlib, "file_digest"):
                    # Raw C-speed file digest with GIL released
                    return hashlib.file_digest(fh, lambda: hashlib.blake2b(digest_size=20)).hexdigest()
                h = hashlib.blake2b(digest_size=20)
                buf = bytearray(CHUNK)
                mv = memoryview(buf)
                while True:
                    if ctrl is not None:
                        ctrl.checkpoint(os.path.basename(path))
                    n = fh.readinto(buf)
                    if not n:
                        break
                    h.update(mv[:n])
                return h.hexdigest()
        except OSError as e:
            if ctrl is not None and ctrl.handle_io_error(e, path, "Verifying file hash", attempt=attempt):
                attempt += 1
                continue
            return None


def keeper_score(f: FileRecord, strategy: str = "smart", preferred_folder: str = "") -> tuple:
    """Higher is better: the copy we keep."""
    name = os.path.splitext(f.name)[0]
    rel = f.rel.lower().replace("\\", "/")
    pref_bonus = 0.0
    if preferred_folder:
        pf = preferred_folder.lower().replace("\\", "/").strip("/")
        if pf and (rel.startswith(pf + "/") or ("/" + pf + "/") in ("/" + rel)):
            pref_bonus = 50.0

    if strategy == "newest":
        return (pref_bonus, f.best_date.timestamp(), f.mtime, f.size)
    if strategy == "oldest":
        return (pref_bonus, -f.best_date.timestamp(), -f.mtime, f.size)
    if strategy == "shortest":
        copy_pen = -10.0 if COPY_PATTERN.search(name) else 0.0
        return (pref_bonus + copy_pen, -rel.count("/"), -len(f.rel), -len(name), f.size)
    if strategy == "sharpest":
        px = (f.width * f.height) if (f.width and f.height) else 0
        sharp = f.sharpness if f.sharpness is not None else 0.0
        return (pref_bonus, px, sharp, f.size, -f.mtime)

    # Default "smart" strategy
    score = pref_bonus
    if COPY_PATTERN.search(name):
        score -= 10.0
    for bad in ("/backup", "backup/", "/old/", "copy of", "/tmp/", "/temp/", "recovered", "_duplicates", "/download", "téléchargement"):
        if bad in "/" + rel:
            score -= 3.0
    if f.date_source == "exif":
        score += 2.5
    if f.camera:
        score += 1.2
    if f.has_gps:
        score += 1.0
    if f.width and f.height:
        score += (f.width * f.height) / 1e7  # bigger picture wins for similar groups
    if f.sharpness is not None:
        score += f.sharpness * 0.04  # sharper burst shot wins (up to +4.0 pts)
    if f.bundle_path:
        score += 4.0  # prefer keeping copies that live inside protected project/app bundles
    score -= len(name) * 0.01
    return (score, f.size, -f.mtime)


def apply_keep_strategy(
    groups: list[DupGroup],
    strategy: str = "smart",
    select_others: bool = True,
    preferred_folder: str = "",
) -> None:
    """Re-rank each group using the chosen strategy and optionally mark non-keepers for removal."""
    for g in groups:
        g.files.sort(key=lambda f: keeper_score(f, strategy=strategy, preferred_folder=preferred_folder), reverse=True)
        g.keep = g.files[0]
        if select_others:
            g.remove = {f.path for f in g.files[1:]}
        else:
            # Make sure new keeper isn't checked if user only re-ranked
            g.remove.discard(g.keep.path)
        if g.kind == "similar" and g.keep.dhash is not None:
            g.distances = {
                f.path: bin(g.keep.dhash ^ f.dhash).count("1")
                for f in g.files if f.dhash is not None
            }
            g.distance = max(g.distances.values(), default=0)


def find_exact(
    files: list[FileRecord],
    progress: ProgressCB | None = None,
    cancel: threading.Event | JobControl | None = None,
    min_size: int = 1,
    control: JobControl | None = None,
) -> list[DupGroup]:
    prog = progress or (lambda *a: None)
    ctrl = control or ensure_control(cancel)
    by_size: dict[int, list[FileRecord]] = defaultdict(list)
    for f in files:
        if f.size >= min_size and not f.junk_reason:
            by_size[f.size].append(f)
    cands = [g for g in by_size.values() if len(g) > 1]

    # Stage 2: partial hash (reuse cached partial_hash; parallel batch for misses)
    flat_cands = [f for g in cands for f in g]
    total = len(flat_cands)
    need_partial = [f for f in flat_cands if not f.partial_hash]
    done = total - len(need_partial)
    if need_partial:
        if len(need_partial) < 16:
            for f in need_partial:
                ctrl.checkpoint(f.name)
                f.partial_hash = _partial_hash(f.path, f.size, ctrl=ctrl)
                done += 1
                if done % 20 == 0 or done == total:
                    prog("Comparing files (quick check)", done, total, f.name)
        else:
            workers = min(4, max(2, (os.cpu_count() or 2)))
            batch_sz = workers * 6
            with ThreadPoolExecutor(max_workers=workers) as pool:
                for start in range(0, len(need_partial), batch_sz):
                    ctrl.checkpoint(need_partial[start].name)
                    batch = need_partial[start:start + batch_sz]
                    futs = {pool.submit(_partial_hash, f.path, f.size, ctrl): f for f in batch}
                    for fut in as_completed(futs):
                        f = futs[fut]
                        try:
                            f.partial_hash = fut.result()
                        except Cancelled:
                            pool.shutdown(wait=False, cancel_futures=True)
                            raise
                        except Exception:
                            f.partial_hash = None
                        done += 1
                        if done % 20 == 0 or done == total:
                            prog("Comparing files (quick check)", done, total, f.name)
    elif total:
        prog("Comparing files (quick check)", total, total, "Restored from hash cache")

    stage2: list[list[FileRecord]] = []
    for group in cands:
        buckets: dict[str, list[FileRecord]] = defaultdict(list)
        for f in group:
            if f.partial_hash:
                buckets[f.partial_hash].append(f)
        stage2.extend(b for b in buckets.values() if len(b) > 1)

    # Stage 3: full hash (reuse cached full_hash; skip for small files already covered by partial)
    total = sum(len(g) for g in stage2)
    done = 0
    groups: list[DupGroup] = []
    for group in stage2:
        ctrl.checkpoint(group[0].name)
        if group[0].size <= 2 * EDGE:
            confirmed = [group]
            done += len(group)
            prog("Verifying duplicates (full content)", done, total, group[0].name)
        else:
            buckets = defaultdict(list)
            for f in group:
                fh = f.full_hash or _full_hash(f.path, f.size, ctrl=ctrl)
                done += 1
                if done % 5 == 0 or done == total:
                    prog("Verifying duplicates (full content)", done, total, f.name)
                if fh:
                    f.full_hash = fh
                    buckets[fh].append(f)
            confirmed = [b for b in buckets.values() if len(b) > 1]
        for b in confirmed:
            ranked = sorted(b, key=keeper_score, reverse=True)
            g = DupGroup("exact", ranked)
            g.keep = ranked[0]
            g.remove = {f.path for f in ranked[1:]}
            g.distances = {f.path: 0 for f in ranked}
            groups.append(g)
    groups.sort(key=lambda g: g.wasted, reverse=True)
    return groups


class _BKTree:
    def __init__(self):
        self.root = None  # (hash, [items], {dist: child})

    def add(self, h: int, item):
        if self.root is None:
            self.root = (h, [item], {})
            return
        node = self.root
        while True:
            d = bin(h ^ node[0]).count("1")
            if d == 0:
                node[1].append(item)
                return
            child = node[2].get(d)
            if child is None:
                node[2][d] = (h, [item], {})
                return
            node = child

    def query(self, h: int, maxd: int):
        out = []
        stack = [self.root] if self.root else []
        while stack:
            node = stack.pop()
            d = bin(h ^ node[0]).count("1")
            if d <= maxd:
                out.extend((d, it) for it in node[1])
            for k, child in node[2].items():
                if d - maxd <= k <= d + maxd:
                    stack.append(child)
        return out


def _aspect_compatible(a: FileRecord, b: FileRecord, max_ratio: float = 1.45) -> bool:
    if not (a.width and a.height and b.width and b.height):
        return True
    ra = a.width / max(1, a.height)
    rb = b.width / max(1, b.height)
    ratio = max(ra, rb) / max(1e-6, min(ra, rb))
    return ratio <= max_ratio


def find_similar(
    files: list[FileRecord],
    exact_groups: list[DupGroup],
    threshold: int = 6,
    progress: ProgressCB | None = None,
    cancel: threading.Event | JobControl | None = None,
    control: JobControl | None = None,
) -> list[DupGroup]:
    """Group visually similar photos that are NOT byte-identical.

    Uses anchor-based medoid clustering over a BK-tree so every member in a group
    is genuinely within `threshold` Hamming distance of the best anchor photo
    (preventing runaway transitive chaining).
    """
    prog = progress or (lambda *a: None)
    ctrl = control or ensure_control(cancel)
    already_removed = set()
    for g in exact_groups:
        already_removed |= {f.path for f in g.files if f is not g.keep}
    imgs = [
        f for f in files
        if f.dhash is not None
        and f.path not in already_removed
        and f.subcategory not in ("Small images & icons",)
        and f.dhash not in (0, (1 << 64) - 1)
    ]
    if len(imgs) < 2:
        return []

    # Sort best-quality images first so they become cluster anchors
    imgs.sort(key=keeper_score, reverse=True)

    tree = _BKTree()
    for i, f in enumerate(imgs):
        tree.add(f.dhash, i)

    assigned = [False] * len(imgs)
    groups: list[DupGroup] = []

    for i, anchor in enumerate(imgs):
        ctrl.checkpoint(anchor.name)
        if i % 50 == 0:
            prog("Finding similar photos", i, len(imgs), anchor.name)
        if assigned[i]:
            continue
        neighbors = tree.query(anchor.dhash, threshold)
        member_indices: list[int] = [i]
        for _d, j in neighbors:
            if j == i or assigned[j]:
                continue
            if not _aspect_compatible(anchor, imgs[j]):
                continue
            member_indices.append(j)
        if len(member_indices) >= 2:
            for idx in member_indices:
                assigned[idx] = True
            fs = sorted((imgs[idx] for idx in member_indices), key=keeper_score, reverse=True)
            keep = fs[0]
            dists = {
                f.path: bin(keep.dhash ^ f.dhash).count("1")
                for f in fs if keep.dhash is not None and f.dhash is not None
            }
            g = DupGroup(
                kind="similar",
                files=fs,
                keep=keep,
                remove=set(),  # similar photos are never auto-selected; user decides
                distance=max(dists.values(), default=0),
                distances=dists,
            )
            groups.append(g)

    prog("Finding similar photos", len(imgs), len(imgs), "")
    groups.sort(key=lambda g: g.potential, reverse=True)
    return groups
