"""High-speed drive scanner:
- Zero-extra-syscall os.scandir() reading cached WIN32_FIND_DATA via DirEntry.stat()
- O(1) relative path & bundle propagation (no per-file os.path.relpath or parent walks)
- Bounded parallel directory traversal (4 workers) with full pause/disconnect resilience
- Persistent SQLite incremental metadata cache skipping unchanged media & PDFs
- Memory-efficient slotted FileRecord dataclasses
"""
from __future__ import annotations

import os
import threading
from collections import defaultdict, deque
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from datetime import datetime
from typing import Callable, Optional

from . import categories as cat
from . import metadata as md
from .index import MetadataCache
from .resilience import Cancelled, ErrorEntry, JobControl, ensure_control

ProgressCB = Callable[[str, int, int, str], None]  # phase, done, total, message
_SEP = os.sep


@dataclass(slots=True)
class BundleRecord:
    """An atomic folder (dev project, website, creative project, portable app)
    that should be protected from being split across category folders."""
    path: str
    rel: str
    name: str
    kind: str
    target_group: str
    file_count: int = 0
    total_size: int = 0
    action: str = "protect"  # protect (leave in place) | move_intact | disband


@dataclass(slots=True)
class FolderStat:
    path: str
    rel: str
    file_count: int
    total_size: int
    direct_files: int
    top_category: str = ""


@dataclass(slots=True)
class FileRecord:
    path: str
    rel: str
    name: str
    ext: str
    size: int
    mtime: float
    category: str
    subcategory: str
    mtime_ns: int = 0
    junk_reason: Optional[str] = None
    width: Optional[int] = None
    height: Optional[int] = None
    camera: Optional[str] = None
    has_gps: bool = False
    gps_coords: Optional[tuple[float, float]] = None
    sharpness: Optional[float] = None
    duration: Optional[float] = None
    date_taken: Optional[datetime] = None
    date_source: str = "modified"  # exif | video | pdf | filename | modified
    dhash: Optional[int] = None
    artist: str = ""
    album: str = ""
    title: str = ""
    pages: Optional[int] = None
    doc_topic: Optional[str] = None
    partial_hash: Optional[str] = None
    full_hash: Optional[str] = None
    bundle_path: Optional[str] = None
    excluded: bool = False
    _folder: str = ""
    _mtime_dt: Optional[datetime] = None

    @property
    def best_date(self) -> datetime:
        if self.date_taken is not None:
            return self.date_taken
        dt = self._mtime_dt
        if dt is None:
            try:
                dt = datetime.fromtimestamp(self.mtime)
            except (OSError, ValueError, OverflowError):
                dt = datetime(1970, 1, 1)
            self._mtime_dt = dt
        return dt

    @property
    def best_ts(self) -> float:
        if self.date_taken is not None:
            try:
                return self.date_taken.timestamp()
            except (OSError, ValueError, OverflowError):
                pass
        return self.mtime

    @property
    def best_year(self) -> int:
        return self.best_date.year

    @property
    def folder(self) -> str:
        return self._folder if self._folder else os.path.dirname(self.rel)

    @property
    def resolution(self) -> str:
        return f"{self.width}×{self.height}" if self.width and self.height else ""

    @property
    def megapixels(self) -> float:
        if self.width and self.height:
            return round((self.width * self.height) / 1_000_000, 1)
        return 0.0

    @property
    def is_blurry(self) -> bool:
        """True for non-tiny photos whose Laplacian sharpness falls below threshold."""
        if self.category != "Photos" or self.sharpness is None:
            return False
        if self.subcategory in ("Screenshots", "Small images & icons"):
            return False
        if self.width and self.height and min(self.width, self.height) < 300:
            return False
        return self.sharpness < 16.0

    @property
    def duration_text(self) -> str:
        return md.format_duration(self.duration)

    @property
    def gps_text(self) -> str:
        return md.format_gps(self.gps_coords)


@dataclass
class ScanResult:
    root: str
    files: list[FileRecord] = field(default_factory=list)
    bundles: list[BundleRecord] = field(default_factory=list)
    skipped_dirs: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    error_entries: list[ErrorEntry] = field(default_factory=list)
    empty_dirs: list[str] = field(default_factory=list)
    exact_groups: list = field(default_factory=list)
    similar_groups: list = field(default_factory=list)
    scan_seconds: float = 0.0
    cache_hits: int = 0
    cache_misses: int = 0
    index_ms: float = 0.0
    health: object = None        # insights.HealthReport (populated by engine)
    search_index: object = None  # index.SearchIndex (populated by engine)

    @property
    def total_size(self) -> int:
        return sum(f.size for f in self.files)

    def by_category(self) -> dict[str, tuple[int, int]]:
        out: dict[str, list[int]] = {}
        for f in self.files:
            key = "Junk" if f.junk_reason else f.category
            c = out.setdefault(key, [0, 0])
            c[0] += 1
            c[1] += f.size
        order = cat.CATEGORY_ORDER + ["Junk"]
        return {k: tuple(out[k]) for k in sorted(out, key=lambda k: order.index(k) if k in order else 99)}

    def by_subcategory(self, category: str) -> dict[str, tuple[int, int]]:
        out: dict[str, list[int]] = {}
        for f in self.files:
            key = "Junk" if f.junk_reason else f.category
            if key != category:
                continue
            sub = f.junk_reason if category == "Junk" else (f.doc_topic or f.subcategory)
            c = out.setdefault(sub, [0, 0])
            c[0] += 1
            c[1] += f.size
        return {k: tuple(v) for k, v in sorted(out.items(), key=lambda kv: kv[1][1], reverse=True)}

    def folder_stats(self, limit: int = 120) -> list[FolderStat]:
        """Compute recursive folder sizes and direct file counts."""
        rec_size: dict[str, int] = defaultdict(int)
        rec_count: dict[str, int] = defaultdict(int)
        direct_count: dict[str, int] = defaultdict(int)
        cat_size: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))

        for f in self.files:
            rel_dir = f.folder
            direct_count[rel_dir] += 1
            cur = rel_dir
            ck = "Junk" if f.junk_reason else f.category
            while True:
                rec_size[cur] += f.size
                rec_count[cur] += 1
                cat_size[cur][ck] += f.size
                if not cur:
                    break
                idx = cur.rfind(_SEP)
                cur = cur[:idx] if idx >= 0 else ""

        stats: list[FolderStat] = []
        for rel_dir, sz in rec_size.items():
            cats = cat_size[rel_dir]
            top_cat = max(cats, key=cats.get) if cats else ""
            full = self.root if not rel_dir else os.path.join(self.root, rel_dir)
            stats.append(FolderStat(
                path=full,
                rel=rel_dir or "(drive root)",
                file_count=rec_count[rel_dir],
                total_size=sz,
                direct_files=direct_count.get(rel_dir, 0),
                top_category=top_cat,
            ))
        stats.sort(key=lambda s: s.total_size, reverse=True)
        return stats[:limit]


def scan(
    root: str,
    progress: ProgressCB | None = None,
    cancel: threading.Event | JobControl | None = None,
    exclude: list[str] | None = None,
    exclude_names: set[str] | None = None,
    similar_images: bool = True,
    detect_bundles: bool = True,
    use_cache: bool = True,
    control: JobControl | None = None,
) -> ScanResult:
    """Phase 1: parallel zero-extra-syscall scandir walk & bundle detection.
    Phase 2: incremental SQLite cache lookup + parallel metadata enrichment for new/changed files."""
    root = os.path.abspath(root)
    res = ScanResult(root=root)
    excl_paths = {os.path.normcase(os.path.abspath(e)) for e in (exclude or [])}
    excl_names = {n.lower() for n in (exclude_names or set())}
    prog = progress or (lambda *a: None)
    ctrl = control or ensure_control(cancel)
    ctrl.add_watch(root, must_exist=True)

    # Pre-load persistent cache in background/upfront so hits are instant
    cached_map: dict[str, tuple] = MetadataCache().load_root(root) if use_cache else {}

    class _RetryDir(Exception):
        pass

    skip_dirs = cat.SKIP_DIRS
    classify = cat.classify
    is_junk = cat.is_junk
    detect_topic = cat.detect_doc_topic
    detect_bundle_fn = cat.detect_bundle
    normcase = os.path.normcase

    def scan_one_dir(dirpath: str, rel_prefix: str, cur_bundle: BundleRecord | None):
        """Scan a single directory with zero extra stat syscalls on Windows (DirEntry.stat)."""
        attempt = 0
        while True:
            ctrl.checkpoint(rel_prefix or "(drive root)")
            dirs: list[tuple[str, str]] = []  # (name, full_path)
            raw_files: list[tuple[str, str, int, float, int]] = []  # (name, full, size, mtime, mtime_ns)
            local_skipped: list[str] = []
            local_errors: list[str] = []
            try:
                with os.scandir(dirpath) as it:
                    for entry in it:
                        try:
                            if entry.is_symlink():
                                if entry.is_dir(follow_symlinks=False):
                                    local_skipped.append(entry.path)
                                continue
                            if entry.is_dir(follow_symlinks=False):
                                dirs.append((entry.name, entry.path))
                            elif entry.is_file(follow_symlinks=False):
                                # Zero extra syscall on Windows: consumes WIN32_FIND_DATA directly!
                                st = entry.stat(follow_symlinks=False)
                                raw_files.append((entry.name, entry.path, st.st_size, st.st_mtime, st.st_mtime_ns))
                        except OSError as e_ent:
                            if ctrl.handle_io_error(e_ent, entry.path, "Inspecting entry", attempt=attempt):
                                raise _RetryDir() from e_ent
                            local_errors.append(f"{entry.path}: {e_ent}")
                break
            except _RetryDir:
                attempt += 1
                continue
            except OSError as e:
                if ctrl.handle_io_error(e, dirpath, "Scanning folder", attempt=attempt):
                    attempt += 1
                    continue
                local_errors.append(f"{dirpath}: {e}")
                return [], [], None, local_skipped, local_errors, False

        dirnames = [d[0] for d in dirs]
        filenames = [rf[0] for rf in raw_files]

        new_bundle = None
        if detect_bundles and cur_bundle is None and rel_prefix:
            detected = detect_bundle_fn(dirpath, dirnames, filenames)
            if detected is not None:
                kind_label, target_group = detected
                new_bundle = BundleRecord(
                    path=dirpath,
                    rel=rel_prefix,
                    name=os.path.basename(dirpath),
                    kind=kind_label,
                    target_group=target_group,
                )
                cur_bundle = new_bundle

        child_tasks: list[tuple[str, str, BundleRecord | None]] = []
        for dname, dfull in dirs:
            low = dname.lower()
            if low in skip_dirs or low in excl_names or normcase(dfull) in excl_paths:
                local_skipped.append(dfull)
            else:
                child_rel = f"{rel_prefix}{_SEP}{dname}" if rel_prefix else dname
                child_tasks.append((dfull, child_rel, cur_bundle))

        is_empty = (not raw_files and not child_tasks and bool(rel_prefix) and cur_bundle is None)

        b_path = cur_bundle.path if cur_bundle is not None else None
        local_records: list[FileRecord] = []
        b_size_add = 0
        for name, full, sz, mtime, mtime_ns in raw_files:
            dot = name.rfind(".")
            ext = name[dot + 1:].lower() if dot > 0 else ""
            category, sub = classify(ext)
            rel = f"{rel_prefix}{_SEP}{name}" if rel_prefix else name
            doc_topic = detect_topic(name, rel_prefix) if category == "Documents" else None
            rec = FileRecord(
                path=full,
                rel=rel,
                name=name,
                ext=ext,
                size=sz,
                mtime=mtime,
                mtime_ns=mtime_ns,
                category=category,
                subcategory=sub,
                junk_reason=is_junk(name, ext, sz),
                doc_topic=doc_topic,
                bundle_path=b_path,
                _folder=rel_prefix,
            )
            local_records.append(rec)
            b_size_add += sz

        if cur_bundle is not None and local_records:
            # Return increments to apply safely under lock
            pass

        return local_records, child_tasks, (new_bundle, cur_bundle, len(local_records), b_size_add), local_skipped, local_errors, is_empty

    # ---- Phase 1: Parallel directory walker (4 workers, work-stealing deque)
    work_q: deque[tuple[str, str, BundleRecord | None]] = deque([(root, "", None)])
    cond = threading.Condition()
    active_workers = [0]
    count_box = [0]
    cancelled_err: list[BaseException] = []
    n_walk_workers = min(4, max(2, (os.cpu_count() or 2)))

    def walk_worker():
        while True:
            with cond:
                while not work_q and active_workers[0] > 0 and not cancelled_err:
                    cond.wait(timeout=0.1)
                if cancelled_err or (not work_q and active_workers[0] == 0):
                    return
                task = work_q.popleft()
                active_workers[0] += 1

            try:
                dirpath, rel_prefix, cur_bundle = task
                recs, children, b_info, skipped, errs, is_empty = scan_one_dir(dirpath, rel_prefix, cur_bundle)
                with cond:
                    if recs:
                        res.files.extend(recs)
                        count_box[0] += len(recs)
                        c_now = count_box[0]
                    else:
                        c_now = count_box[0]
                    if skipped:
                        res.skipped_dirs.extend(skipped)
                    if errs:
                        res.errors.extend(errs)
                    if is_empty:
                        res.empty_dirs.append(dirpath)
                    if b_info is not None:
                        new_b, target_b, f_add, s_add = b_info
                        if new_b is not None:
                            res.bundles.append(new_b)
                        if target_b is not None and f_add:
                            target_b.file_count += f_add
                            target_b.total_size += s_add
                    if children:
                        work_q.extend(children)
                    active_workers[0] -= 1
                    cond.notify_all()
                if recs and c_now % 250 < len(recs):
                    prog("Scanning folders", c_now, 0, rel_prefix or "(drive root)")
            except Cancelled as ce:
                with cond:
                    cancelled_err.append(ce)
                    active_workers[0] -= 1
                    cond.notify_all()
                return
            except Exception as exc:
                with cond:
                    res.errors.append(str(exc))
                    active_workers[0] -= 1
                    cond.notify_all()

    threads = [threading.Thread(target=walk_worker, name=f"ScanWalk-{i}", daemon=True) for i in range(n_walk_workers)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    if cancelled_err:
        raise cancelled_err[0]

    prog("Scanning folders", len(res.files), len(res.files), f"{len(res.files):,} files found")
    res.bundles.sort(key=lambda b: b.total_size, reverse=True)

    # ---- Phase 2: Instant Incremental Cache Lookup + Parallel Enrichment for Cache Misses
    to_enrich: list[FileRecord] = []
    cache_hits = 0
    for f in res.files:
        if f.junk_reason:
            continue
        needs_meta = (
            f.category in ("Photos", "Videos", "Music")
            or (f.category == "Documents" and f.ext == "pdf")
        )
        cached_row = cached_map.get(f.rel.lower()) if cached_map else None
        if cached_row is not None and MetadataCache.apply_cached(f, cached_row, want_hash=similar_images):
            cache_hits += 1
            continue
        if needs_meta:
            to_enrich.append(f)

    res.cache_hits = cache_hits
    res.cache_misses = len(to_enrich)

    total = len(to_enrich)

    def _enrich_resilient(rec: FileRecord) -> None:
        attempt = 0
        while True:
            ctrl.checkpoint(rec.name)
            try:
                enrich(rec, want_hash=similar_images)
                return
            except Cancelled:
                raise
            except OSError as e:
                if ctrl.handle_io_error(e, rec.path, "Reading metadata", attempt=attempt):
                    attempt += 1
                    continue
                res.errors.append(f"{rec.path}: {e}")
                return
            except Exception as e:
                if ctrl.handle_io_error(e, rec.path, "Reading metadata", attempt=attempt, max_retries=0):
                    attempt += 1
                    continue
                res.errors.append(f"{rec.path}: {e}")
                return

    if total > 0:
        workers = min(8, max(2, (os.cpu_count() or 2)))
        if total < 20:
            for i, f in enumerate(to_enrich, 1):
                _enrich_resilient(f)
                prog("Analyzing media & document metadata", i, total, f.name)
        else:
            done_n = 0
            batch_size = workers * 4
            with ThreadPoolExecutor(max_workers=workers) as pool:
                for start in range(0, total, batch_size):
                    ctrl.checkpoint(to_enrich[start].name)
                    batch = to_enrich[start:start + batch_size]
                    futures = {pool.submit(_enrich_resilient, f): f for f in batch}
                    for fut in as_completed(futures):
                        f = futures[fut]
                        try:
                            fut.result()
                        except Cancelled:
                            pool.shutdown(wait=False, cancel_futures=True)
                            raise
                        except Exception as e:
                            ctrl.handle_io_error(e, f.path, "Reading metadata", max_retries=0)
                        done_n += 1
                        if done_n % 16 == 0 or done_n == total:
                            prog("Analyzing media & document metadata", done_n, total, f.name)
    elif cache_hits > 0:
        prog("Metadata cache hit", cache_hits, cache_hits, f"{cache_hits:,} files restored from index cache")

    # Date fallback from filename for all remaining files
    for f in res.files:
        if f.date_taken is None and not f.junk_reason:
            d = md.date_from_name(f.name)
            if d:
                f.date_taken, f.date_source = d, "filename"

    res.error_entries = list(ctrl.errors)
    return res


def enrich(f: FileRecord, want_hash: bool = True) -> None:
    if f.category == "Photos":
        if f.subcategory == "Images":
            info = md.image_info(f.path, want_hash=want_hash, want_sharpness=True)
        else:
            info = md.image_info(f.path, want_hash=False, want_sharpness=False)
        f.width, f.height = info.get("width"), info.get("height")
        f.camera = info.get("camera")
        f.has_gps = info.get("has_gps", False)
        f.gps_coords = info.get("gps_coords")
        f.dhash = info.get("dhash")
        f.sharpness = info.get("sharpness")
        if info.get("date_taken"):
            f.date_taken, f.date_source = info["date_taken"], "exif"
        else:
            d = md.date_from_name(f.name)
            if d:
                f.date_taken, f.date_source = d, "filename"
        if f.subcategory != "RAW":
            f.subcategory = md.image_kind(f.name, info, f.ext)
    elif f.category == "Videos":
        dt = None
        if f.ext in ("mp4", "m4v", "mov", "3gp", "3g2"):
            vinfo = md.video_info(f.path)
            dt = vinfo.get("date_taken")
            f.duration = vinfo.get("duration")
            if dt:
                f.date_source = "video"
        if not dt:
            dt = md.date_from_name(f.name)
            if dt:
                f.date_source = "filename"
        f.date_taken = dt
        kind = md.messaging_kind(f.name)
        lname = f.name.lower()
        if kind:
            f.subcategory = kind
        elif md.is_drone_or_action(f.name):
            f.subcategory = "Drone & Action"
        elif ("screen" in lname and ("record" in lname or "rec" in lname)) or lname.startswith("rpreplay"):
            f.subcategory = "Screen recordings"
        else:
            f.subcategory = "Videos"
    elif f.category == "Music":
        if md.messaging_kind(f.name) or (f.ext in ("amr", "ptt", "opus") and f.size < 5_000_000):
            f.subcategory = "Voice notes"
        tags = md.audio_tags(f.path)
        f.artist = tags.get("artist", "")
        f.album = tags.get("album", "")
        f.title = tags.get("title", "")
        f.duration = tags.get("duration")
        if tags.get("year") and not f.date_taken:
            try:
                f.date_taken = datetime(tags["year"], 1, 1)
                f.date_source = "tag"
            except ValueError:
                pass
    elif f.category == "Documents" and f.ext == "pdf":
        pinfo = md.pdf_info(f.path)
        if pinfo.get("date_taken"):
            f.date_taken = pinfo["date_taken"]
            f.date_source = "pdf"
        if pinfo.get("title"):
            f.title = pinfo["title"]
        if pinfo.get("pages"):
            f.pages = pinfo["pages"]


def rel_short(path: str, root: str, width: int = 70) -> str:
    r = os.path.relpath(path, root)
    return r if len(r) <= width else "…" + r[-width:]


def human_size(n: float) -> str:
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if abs(n) < 1024 or unit == "TB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} TB"
