"""Build an organize plan (dry run), preview destination folder tree, apply it safely,
manage quarantine (including safe Windows Recycle Bin cleanup), and undo operations."""
from __future__ import annotations

import csv
import ctypes
import json
import os
import re
import shutil
import sys
import threading
from dataclasses import dataclass, field
from datetime import datetime

from .categories import COPY_PATTERN
from .metadata import format_duration, format_gps
from .resilience import Cancelled, JobControl, classify_error, ensure_control, log_dir as app_log_dir
from .scanner import FileRecord, ProgressCB, ScanResult

LOG_DIR = "_DriveTidy_logs"
DUP_DIR = "_Duplicates"
JUNK_DIR = "_Junk"
MONTHS = [
    "01 January", "02 February", "03 March", "04 April", "05 May", "06 June",
    "07 July", "08 August", "09 September", "10 October", "11 November", "12 December",
]
_BAD = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
_MESSY_SUFFIX = re.compile(r"(\s*\(\d+\)|\s*-\s*copy(\s*\(\d+\))?|\s*_copy\d*)+$", re.IGNORECASE)
_ALREADY_DATED = re.compile(r"^\d{4}[-_.]\d{2}[-_.]\d{2}")


@dataclass
class CustomRule:
    name: str
    match_type: str      # "ext" | "contains" | "regex"
    pattern: str
    target_folder: str
    enabled: bool = True

    def matches(self, f: FileRecord) -> bool:
        if not self.enabled or not self.pattern.strip():
            return False
        pat = self.pattern.strip()
        if self.match_type == "ext":
            exts = {e.strip().lstrip(".").lower() for e in re.split(r"[,;\s]+", pat) if e.strip()}
            return f.ext.lower() in exts
        if self.match_type == "contains":
            terms = [t.strip().lower() for t in pat.split(",") if t.strip()]
            hay = f.rel.lower()
            return any(t in hay for t in terms)
        if self.match_type == "regex":
            try:
                return bool(re.search(pat, f.name, re.IGNORECASE))
            except re.error:
                return False
        return False


@dataclass
class Options:
    dest_root: str
    mode: str = "move"                   # move | copy
    date_scheme: str = "year_month"      # year | year_month | year_month_day
    duplicates: str = "quarantine"       # quarantine | leave
    junk: str = "quarantine"             # quarantine | leave
    keep_doc_folder: bool = True         # Documents/PDF/<original parent folder>/file
    doc_by_topic: bool = True            # Route smart topics (Finance, Identity, Medical, Scans...)
    music_by_artist: bool = True
    photo_by_camera: bool = False        # Photos/Year/Month/<Camera>/file
    rename_mode: str = "keep"            # keep | date_prefix | clean_name
    only_clean: bool = False             # Only quarantine duplicates & junk + remove empty dirs
    remove_empty_dirs: bool = True
    categories: set = field(default_factory=lambda: {
        "Photos", "Videos", "Music", "Documents", "Medical imaging", "Design", "Archives",
        "Software", "Code", "Fonts", "Email & contacts", "Databases", "Other",
    })
    custom_rules: list[CustomRule] = field(default_factory=list)
    bundle_actions: dict[str, str] = field(default_factory=dict)  # normcase(bundle_path) -> protect|move_intact|disband


PRESETS: dict[str, dict] = {
    "balanced": {
        "label": "Balanced Clean",
        "description": "Smart year/month media folders, smart document topics, Music by Artist, protect projects.",
        "date_scheme": "year_month",
        "doc_by_topic": True,
        "keep_doc_folder": True,
        "music_by_artist": True,
        "photo_by_camera": False,
        "rename_mode": "keep",
        "only_clean": False,
        "duplicates": "quarantine",
        "junk": "quarantine",
        "remove_empty_dirs": True,
    },
    "photographer": {
        "label": "Photographer Archive",
        "description": "Photos by Year/Month/Camera, RAW separated, date-prefix filenames (YYYY-MM-DD_name).",
        "date_scheme": "year_month",
        "doc_by_topic": False,
        "keep_doc_folder": True,
        "music_by_artist": True,
        "photo_by_camera": True,
        "rename_mode": "date_prefix",
        "only_clean": False,
        "duplicates": "quarantine",
        "junk": "quarantine",
        "remove_empty_dirs": True,
    },
    "documents": {
        "label": "Document & Office Tidy",
        "description": "Groups Finance, Identity, Medical, Work & Scans automatically while cleaning filenames.",
        "date_scheme": "year",
        "doc_by_topic": True,
        "keep_doc_folder": True,
        "music_by_artist": True,
        "photo_by_camera": False,
        "rename_mode": "clean_name",
        "only_clean": False,
        "duplicates": "quarantine",
        "junk": "quarantine",
        "remove_empty_dirs": True,
    },
    "minimalist": {
        "label": "Minimalist (Shallow)",
        "description": "Shallow Year-only folders with clean names and minimal nesting.",
        "date_scheme": "year",
        "doc_by_topic": False,
        "keep_doc_folder": False,
        "music_by_artist": False,
        "photo_by_camera": False,
        "rename_mode": "clean_name",
        "only_clean": False,
        "duplicates": "quarantine",
        "junk": "quarantine",
        "remove_empty_dirs": True,
    },
    "clean_only": {
        "label": "Clean Only (No Moving)",
        "description": "Only isolates duplicates & junk into _Duplicates/_Junk and cleans empty folders.",
        "date_scheme": "year_month",
        "doc_by_topic": True,
        "keep_doc_folder": True,
        "music_by_artist": True,
        "photo_by_camera": False,
        "rename_mode": "keep",
        "only_clean": True,
        "duplicates": "quarantine",
        "junk": "quarantine",
        "remove_empty_dirs": True,
    },
}


@dataclass
class PlanItem:
    src: str
    dst: str
    kind: str      # organize | duplicate | junk | bundle
    reason: str
    size: int
    category: str = ""
    is_bundle: bool = False


def safe(name: str) -> str:
    name = _BAD.sub("_", name).strip(" .")
    return name or "_"


def _win_long(path: str) -> str:
    """Apply Windows extended-length path prefix when needed to prevent MAX_PATH errors."""
    if sys.platform.startswith("win") and len(path) >= 245 and not path.startswith("\\\\?\\"):
        abspath = os.path.abspath(path)
        if abspath.startswith("\\\\"):
            return "\\\\?\\UNC\\" + abspath[2:]
        return "\\\\?\\" + abspath
    return path


def destination_free_space(dest_root: str, fallback_root: str) -> int | None:
    """Return free bytes on the actual volume where dest_root lives."""
    cur = os.path.abspath(dest_root)
    while cur:
        if os.path.exists(cur):
            try:
                return shutil.disk_usage(cur).free
            except OSError:
                break
        parent = os.path.dirname(cur)
        if parent == cur:
            break
        cur = parent
    try:
        return shutil.disk_usage(fallback_root).free
    except OSError:
        return None


def _date_parts(f: FileRecord, scheme: str) -> list[str]:
    d = f.best_date
    if scheme == "year":
        return [str(d.year)]
    if scheme == "year_month_day":
        return [str(d.year), MONTHS[d.month - 1], d.strftime("%Y-%m-%d")]
    return [str(d.year), MONTHS[d.month - 1]]


def format_target_filename(f: FileRecord, opt: Options) -> str:
    """Apply optional smart filename formatting while preserving extension."""
    stem, ext = os.path.splitext(f.name)
    if opt.rename_mode == "clean_name":
        cleaned = _MESSY_SUFFIX.sub("", stem)
        cleaned = re.sub(r"^(copy of|copie de)\s+", "", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"[\s_]{2,}", " ", cleaned).strip(" ._-")
        if cleaned:
            stem = cleaned
        return safe(stem) + ext
    if opt.rename_mode == "date_prefix":
        if f.category in ("Photos", "Videos") and not _ALREADY_DATED.match(stem):
            prefix = f.best_date.strftime("%Y-%m-%d")
            return f"{prefix}_{safe(stem)}{ext}"
    return f.name


def target_parts(f: FileRecord, opt: Options) -> tuple[list[str], str]:
    """Return (path_parts, human_reason)."""
    # 1. User custom rules take top priority
    for rule in opt.custom_rules:
        if rule.matches(f):
            parts = [safe(p) for p in re.split(r"[/\\]+", rule.target_folder.strip()) if p.strip()]
            if parts:
                return parts, f"Rule: {rule.name}"

    c, s = f.category, f.subcategory
    parent = os.path.basename(os.path.dirname(f.rel))

    if c == "Photos":
        if s in ("Camera", "Other pictures"):
            parts = ["Photos", *_date_parts(f, opt.date_scheme)]
            if opt.photo_by_camera and f.camera:
                parts.append(safe(f.camera))
            why = f"Photos › {s}"
            if f.date_taken:
                why += f" · date from {f.date_source}"
            return parts, why
        if s == "RAW":
            return ["Photos", "RAW", *_date_parts(f, opt.date_scheme)], f"Photos › RAW · {f.date_source}"
        if s in ("Screenshots", "WhatsApp", "Telegram", "Signal", "Social & Messenger"):
            return ["Photos", s, str(f.best_date.year)], f"Photos › {s}"
        return ["Photos", s], f"Photos › {s}"

    if c == "Videos":
        if s == "Videos":
            scheme = "year" if opt.date_scheme == "year" else "year_month"
            why = "Videos" + (f" · date from {f.date_source}" if f.date_taken else "")
            return ["Videos", *_date_parts(f, scheme)], why
        return ["Videos", s, str(f.best_date.year)], f"Videos › {s}"

    if c == "Music":
        if s == "Voice notes":
            return ["Music", "Voice notes", str(f.best_date.year)], "Music › Voice notes"
        if opt.music_by_artist and f.artist:
            parts = ["Music", safe(f.artist)]
            if f.album:
                parts.append(safe(f.album))
            return parts, f"Music › {f.artist}"
        return ["Music", "Unsorted"], "Music › Unsorted"

    if c == "Documents":
        if opt.doc_by_topic and f.doc_topic:
            parts = ["Documents", safe(f.doc_topic)]
            if opt.keep_doc_folder and parent and parent.lower() != f.doc_topic.lower():
                parts.append(safe(parent))
            return parts, f"Smart topic › {f.doc_topic}"
        parts = ["Documents", s] if s and s != c else ["Documents"]
        if opt.keep_doc_folder and parent:
            parts.append(safe(parent))
        return parts, f"Documents › {s}"

    if c == "Other":
        folder = os.path.dirname(f.rel)
        parts = ["Other", *[safe(p) for p in folder.split(os.sep) if p]] if folder else ["Other"]
        return parts, "Other (preserved path)"

    parts = [c, s] if s and s != c else [c]
    if opt.keep_doc_folder and parent and c in ("Design", "Medical imaging", "Code"):
        parts.append(safe(parent))
    return parts, f"{c} › {s}"


def build_plan(res: ScanResult, opt: Options, dup_remove: set[str]) -> list[PlanItem]:
    dest = os.path.abspath(opt.dest_root)
    root = os.path.abspath(res.root)
    same_root = os.path.normcase(dest) == os.path.normcase(root)
    spec_norms = [os.path.normcase(os.path.abspath(p)) for p in special_dirs(dest)]

    items: list[PlanItem] = []
    taken: set[str] = set()
    existing_cache: dict[str, set[str]] = {}

    def in_special(path: str) -> bool:
        np = os.path.normcase(os.path.abspath(path))
        return any(np == sp or np.startswith(sp + os.sep) for sp in spec_norms)

    def unique(path: str) -> str:
        base, ext = os.path.splitext(path)
        cand, n = path, 2
        while True:
            key = os.path.normcase(cand)
            d = os.path.dirname(cand)
            if d not in existing_cache:
                try:
                    existing_cache[d] = {os.path.normcase(os.path.join(d, x)) for x in os.listdir(d)}
                except OSError:
                    existing_cache[d] = set()
            if key not in taken and key not in existing_cache[d]:
                taken.add(key)
                return cand
            cand = f"{base} ({n}){ext}"
            n += 1

    # Determine bundle handling map
    bundle_actions: dict[str, str] = {}
    for b in res.bundles:
        key = os.path.normcase(os.path.abspath(b.path))
        act = opt.bundle_actions.get(key, b.action)
        bundle_actions[key] = act
        if act == "move_intact" and not opt.only_clean:
            if not same_root and os.path.normcase(b.path).startswith(os.path.normcase(dest) + os.sep):
                continue
            dst_dir = os.path.join(dest, safe(b.target_group), safe(b.name))
            if os.path.normcase(b.path) != os.path.normcase(dst_dir):
                dst_u = unique(dst_dir)
                items.append(PlanItem(
                    src=b.path,
                    dst=dst_u,
                    kind="bundle",
                    reason=f"Intact {b.kind} ({b.file_count:,} files)",
                    size=b.total_size,
                    category=b.target_group,
                    is_bundle=True,
                ))

    for f in sorted(res.files, key=lambda x: x.rel.lower()):
        if f.excluded or in_special(f.path):
            continue

        # Respect protected / intact bundles!
        if f.bundle_path:
            bkey = os.path.normcase(os.path.abspath(f.bundle_path))
            bact = bundle_actions.get(bkey, "protect")
            if bact in ("protect", "move_intact"):
                continue

        if f.path in dup_remove:
            if opt.duplicates == "quarantine":
                dst = unique(os.path.join(dest, DUP_DIR, f.rel))
                items.append(PlanItem(f.path, dst, "duplicate", "Duplicate copy", f.size, f.category))
            continue

        if f.junk_reason:
            if opt.junk == "quarantine":
                dst = unique(os.path.join(dest, JUNK_DIR, f.rel))
                items.append(PlanItem(f.path, dst, "junk", f.junk_reason, f.size, "Junk"))
            continue

        if opt.only_clean:
            continue

        if f.category not in opt.categories:
            continue

        # Skip files already inside a dedicated destination subfolder (unless organizing in-place)
        if not same_root and os.path.normcase(f.path).startswith(os.path.normcase(dest) + os.sep):
            continue

        parts, why = target_parts(f, opt)
        dst_dir = os.path.join(dest, *parts)
        new_name = format_target_filename(f, opt)
        if os.path.normcase(os.path.dirname(f.path)) == os.path.normcase(dst_dir) and os.path.normcase(f.name) == os.path.normcase(new_name):
            continue  # already in place

        dst = unique(os.path.join(dst_dir, new_name))
        items.append(PlanItem(f.path, dst, "organize", why, f.size, f.category))

    return items


def build_tree_preview(plan: list[PlanItem], dest_root: str) -> dict:
    """Build a nested dictionary summarizing the planned destination folder hierarchy.

    Node shape: {"name": str, "files": int, "size": int, "kinds": set[str], "children": dict[str, node]}
    """
    dest = os.path.abspath(dest_root)
    tree = {"name": os.path.basename(dest) or dest, "files": 0, "size": 0, "kinds": set(), "children": {}}
    for it in plan:
        rel_dir = os.path.relpath(it.dst if it.is_bundle else os.path.dirname(it.dst), dest)
        parts = [] if rel_dir in (".", "") else rel_dir.split(os.sep)
        node = tree
        node["files"] += 1
        node["size"] += it.size
        node["kinds"].add(it.kind)
        for p in parts:
            child = node["children"].get(p)
            if child is None:
                child = {"name": p, "files": 0, "size": 0, "kinds": set(), "children": {}}
                node["children"][p] = child
            child["files"] += 1
            child["size"] += it.size
            child["kinds"].add(it.kind)
            node = child
    return tree


def _safe_copy_file(src_p: str, dst_p: str, ctrl: JobControl, display_name: str) -> None:
    """Chunked, pausable, crash-safe file copy that cleans up half-written partials on error."""
    tmp_dst = dst_p + ".drivetidy_part"
    try:
        with open(src_p, "rb") as rf, open(tmp_dst, "wb") as wf:
            while True:
                ctrl.checkpoint(display_name)
                buf = rf.read(1024 * 1024)
                if not buf:
                    break
                wf.write(buf)
        shutil.copystat(src_p, tmp_dst)
        os.replace(tmp_dst, dst_p)
    except BaseException:
        try:
            if os.path.exists(tmp_dst):
                os.remove(tmp_dst)
        except OSError:
            pass
        raise


def apply_plan(
    plan: list[PlanItem],
    opt: Options,
    root: str,
    progress: ProgressCB | None = None,
    cancel: threading.Event | JobControl | None = None,
    control: JobControl | None = None,
) -> dict:
    prog = progress or (lambda *a: None)
    ctrl = control or ensure_control(cancel)
    dest = os.path.abspath(opt.dest_root)
    root_abs = os.path.abspath(root)
    ctrl.add_watch(root_abs, must_exist=True)
    ctrl.add_watch(dest, must_exist=False)  # volume must stay online even before dest dir exists

    log_dir = os.path.join(dest, LOG_DIR)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    log_path = os.path.join(log_dir, f"operation_{stamp}.json")
    recovery_dir = os.path.join(app_log_dir(), "recovery_logs")
    recovery_path = os.path.join(recovery_dir, f"operation_{stamp}.json")

    log = {
        "created": datetime.now().isoformat(timespec="seconds"),
        "root": root_abs,
        "dest": dest,
        "mode": opt.mode,
        "done": [],
        "created_dirs": [],
        "errors": [],
        "complete": False,
    }
    created_dirs: set[str] = set()

    def save():
        log["created_dirs"] = sorted(created_dirs, key=len, reverse=True)
        payload = json.dumps(log, ensure_ascii=False, indent=1)
        # Always try saving on the destination drive first
        try:
            os.makedirs(log_dir, exist_ok=True)
            tmp = log_path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as fh:
                fh.write(payload)
            os.replace(tmp, log_path)
            return
        except OSError:
            pass
        # Fallback mirror in %LOCALAPPDATA%\DriveTidy\recovery_logs if drive disconnected!
        try:
            os.makedirs(recovery_dir, exist_ok=True)
            tmp = recovery_path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as fh:
                fh.write(payload)
            os.replace(tmp, recovery_path)
        except OSError:
            pass

    # Flush undo log immediately whenever the job pauses (user pause or drive disconnect!)
    prev_hook = ctrl.on_pause_hook
    def _on_pause_flush():
        save()
        if prev_hook:
            prev_hook()
    ctrl.on_pause_hook = _on_pause_flush

    def ensure_dir(d: str) -> None:
        if os.path.isdir(_win_long(d)):
            return
        to_make = []
        cur = os.path.abspath(d)
        while cur and not os.path.isdir(_win_long(cur)):
            to_make.append(cur)
            parent = os.path.dirname(cur)
            if parent == cur:
                break
            cur = parent
        os.makedirs(_win_long(d), exist_ok=True)
        for m in to_make:
            created_dirs.add(m)

    try:
        # Ensure log directory exists (resilient to disconnect)
        attempt_init = 0
        while True:
            ctrl.checkpoint("Preparing destination")
            try:
                os.makedirs(log_dir, exist_ok=True)
                break
            except OSError as e:
                if ctrl.handle_io_error(e, log_dir, "Creating log folder", attempt=attempt_init, pause_on_disk_full=True):
                    attempt_init += 1
                    continue
                raise

        for i, it in enumerate(plan, 1):
            base_name = os.path.basename(it.src)
            ctrl.checkpoint(base_name)
            prog("Organizing files", i, len(plan), base_name)
            attempt = 0
            while True:
                ctrl.checkpoint(base_name)
                try:
                    d = os.path.dirname(it.dst)
                    ensure_dir(d)
                    src_p = _win_long(it.src)
                    dst_p = _win_long(it.dst)
                    if os.path.exists(dst_p):
                        raise FileExistsError(it.dst)

                    if it.is_bundle:
                        if opt.mode == "copy":
                            shutil.copytree(src_p, dst_p)
                            op = "copy_dir"
                        else:
                            shutil.move(src_p, dst_p)
                            op = "move_dir"
                    elif opt.mode == "copy" and it.kind == "organize":
                        _safe_copy_file(src_p, dst_p, ctrl, base_name)
                        op = "copy"
                    else:
                        # Fast atomic rename on same volume; crash-safe copy+remove across volumes
                        try:
                            os.rename(src_p, dst_p)
                        except OSError:
                            _safe_copy_file(src_p, dst_p, ctrl, base_name)
                            os.remove(src_p)
                        op = "move"

                    log["done"].append({"op": op, "src": it.src, "dst": it.dst, "kind": it.kind})
                    break
                except Cancelled:
                    raise
                except Exception as e:
                    action_lbl = "Copying file" if (opt.mode == "copy" and it.kind == "organize") else "Moving file"
                    if ctrl.handle_io_error(e, it.src, action_lbl, attempt=attempt, pause_on_disk_full=True):
                        attempt += 1
                        continue
                    entry = classify_error(e, it.src, action_lbl)
                    log["errors"].append({
                        "src": it.src, "dst": it.dst,
                        "error": f"{entry.category}: {entry.message}",
                        "raw": entry.raw,
                    })
                    break
            if i % 100 == 0:
                save()

        if opt.remove_empty_dirs and opt.mode == "move":
            ctrl.checkpoint("Cleaning empty folders")
            same = os.path.normcase(dest) == os.path.normcase(root_abs)
            keep_dirs = {os.path.join(dest, LOG_DIR)} if same else {dest}
            log["removed_dirs"] = remove_empty_dirs(root_abs, keep=keep_dirs)
        log["complete"] = True
    except Cancelled:
        log["cancelled"] = True
    finally:
        ctrl.on_pause_hook = prev_hook
        save()
    return {
        "log": log_path if os.path.exists(log_path) else recovery_path,
        "done": len(log["done"]),
        "errors": log["errors"],
        "error_entries": list(ctrl.errors),
        "recoveries": ctrl.disconnect_recoveries,
        "cancelled": log.get("cancelled", False),
    }


def remove_empty_dirs(root: str, keep: set[str]) -> list[str]:
    removed = []
    if not os.path.isdir(root):
        return removed
    root_n = os.path.normcase(os.path.abspath(root))
    keep_n = {os.path.normcase(os.path.abspath(k)) for k in keep}
    for dirpath, _dirnames, _filenames in os.walk(root, topdown=False):
        n = os.path.normcase(os.path.abspath(dirpath))
        if n == root_n or any(n == k or n.startswith(k + os.sep) for k in keep_n):
            continue
        low = os.path.basename(dirpath).lower()
        if low in ("system volume information", "$recycle.bin", LOG_DIR.lower()):
            continue
        try:
            if not os.listdir(_win_long(dirpath)):
                os.rmdir(_win_long(dirpath))
                removed.append(dirpath)
        except OSError:
            pass
    return removed


def list_logs(dest_root: str) -> list[dict]:
    d = os.path.join(dest_root, LOG_DIR)
    out = []
    if not os.path.isdir(d):
        return out
    for n in sorted(os.listdir(d), reverse=True):
        if n.startswith("operation_") and n.endswith(".json"):
            p = os.path.join(d, n)
            try:
                with open(p, encoding="utf-8") as fh:
                    data = json.load(fh)
                done = data.get("done", [])
                by_kind = {}
                for item in done:
                    k = item.get("kind", "organize")
                    by_kind[k] = by_kind.get(k, 0) + 1
                out.append({
                    "path": p,
                    "created": data.get("created"),
                    "mode": data.get("mode"),
                    "root": data.get("root", ""),
                    "dest": data.get("dest", ""),
                    "count": len(done),
                    "by_kind": by_kind,
                    "undone": data.get("undone", False),
                    "errors": len(data.get("errors", [])),
                    "cancelled": data.get("cancelled", False),
                })
            except Exception:
                continue
    return out


def undo(
    log_path: str,
    progress: ProgressCB | None = None,
    cancel: threading.Event | JobControl | None = None,
    control: JobControl | None = None,
) -> dict:
    prog = progress or (lambda *a: None)
    ctrl = control or ensure_control(cancel)
    with open(log_path, encoding="utf-8") as fh:
        log = json.load(fh)
    if log.get("undone"):
        return {"restored": 0, "errors": ["Already undone"], "error_entries": [], "cancelled": False}

    if log.get("root"):
        ctrl.add_watch(log["root"], must_exist=False)
    if log.get("dest"):
        ctrl.add_watch(log["dest"], must_exist=False)

    # Re-create removed source folders first
    for d in log.get("removed_dirs", []):
        try:
            os.makedirs(_win_long(d), exist_ok=True)
        except OSError:
            pass

    done = list(log.get("done", []))
    errors, restored = [], 0
    cancelled = False
    remaining = list(done)
    try:
        for i in range(1, len(done) + 1):
            e = done[-i]
            bname = os.path.basename(e["src"])
            ctrl.checkpoint(bname)
            prog("Undoing", i, len(done), bname)
            attempt = 0
            while True:
                ctrl.checkpoint(bname)
                try:
                    src_p = _win_long(e["src"])
                    dst_p = _win_long(e["dst"])
                    op = e["op"]
                    if op == "copy":
                        if os.path.exists(dst_p):
                            os.remove(dst_p)
                    elif op == "copy_dir":
                        if os.path.isdir(dst_p):
                            shutil.rmtree(dst_p)
                    elif op == "move_dir":
                        if os.path.exists(src_p):
                            raise FileExistsError(f"Original folder location is occupied: {e['src']}")
                        os.makedirs(_win_long(os.path.dirname(e["src"])), exist_ok=True)
                        shutil.move(dst_p, src_p)
                    else:
                        if os.path.exists(src_p):
                            raise FileExistsError(f"Original location is occupied: {e['src']}")
                        os.makedirs(_win_long(os.path.dirname(e["src"])), exist_ok=True)
                        try:
                            os.rename(dst_p, src_p)
                        except OSError:
                            _safe_copy_file(dst_p, src_p, ctrl, bname)
                            os.remove(dst_p)
                    restored += 1
                    remaining.remove(e)
                    break
                except Cancelled:
                    raise
                except Exception as ex:
                    if ctrl.handle_io_error(ex, e["dst"], "Restoring file", attempt=attempt):
                        attempt += 1
                        continue
                    entry = classify_error(ex, e["dst"], "Restoring file")
                    errors.append(f"{os.path.basename(e['dst'])}: {entry.category} — {entry.message}")
                    break
    except Cancelled:
        cancelled = True
        log["done"] = remaining

    if not cancelled:
        created_dirs = log.get("created_dirs")
        if created_dirs:
            for d in sorted(created_dirs, key=len, reverse=True):
                try:
                    if os.path.isdir(_win_long(d)) and not os.listdir(_win_long(d)):
                        os.rmdir(_win_long(d))
                except OSError:
                    pass
        else:
            dest = log.get("dest", "")
            root = log.get("root", "")
            if dest and os.path.normcase(dest) != os.path.normcase(root):
                remove_empty_dirs(dest, keep={os.path.join(dest, LOG_DIR)})
        log["undone"] = datetime.now().isoformat(timespec="seconds")

    log["undo_errors"] = errors
    try:
        tmp = log_path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(log, fh, ensure_ascii=False, indent=1)
        os.replace(tmp, log_path)
    except OSError:
        pass
    return {
        "restored": restored,
        "errors": errors,
        "error_entries": list(ctrl.errors),
        "recoveries": ctrl.disconnect_recoveries,
        "cancelled": cancelled,
    }


def inspect_quarantine(dest_root: str) -> dict:
    """Scan _Duplicates and _Junk inside dest_root for safe inspection & cleanup."""
    out = {"duplicates": [], "junk": [], "dup_size": 0, "junk_size": 0}
    if not dest_root or not os.path.isdir(dest_root):
        return out
    for key, folder_name, size_key in (("duplicates", DUP_DIR, "dup_size"), ("junk", JUNK_DIR, "junk_size")):
        qdir = os.path.join(dest_root, folder_name)
        if not os.path.isdir(qdir):
            continue
        for dirpath, _dirnames, filenames in os.walk(qdir):
            for fn in filenames:
                full = os.path.join(dirpath, fn)
                try:
                    sz = os.path.getsize(full)
                except OSError:
                    sz = 0
                out[key].append({
                    "path": full,
                    "rel": os.path.relpath(full, qdir),
                    "name": fn,
                    "size": sz,
                    "bucket": folder_name,
                })
                out[size_key] += sz
        out[key].sort(key=lambda x: x["size"], reverse=True)
    return out


def send_to_recycle_bin(paths: list[str]) -> tuple[int, list[str]]:
    """Safely move files/folders to the Windows Recycle Bin (recoverable!)."""
    existing = [os.path.abspath(p) for p in paths if os.path.exists(p)]
    if not existing:
        return 0, []
    errors: list[str] = []
    if sys.platform.startswith("win"):
        class SHFILEOPSTRUCTW(ctypes.Structure):
            _fields_ = [
                ("hwnd", ctypes.c_void_p),
                ("wFunc", ctypes.c_uint),
                ("pFrom", ctypes.c_wchar_p),
                ("pTo", ctypes.c_wchar_p),
                ("fFlags", ctypes.c_ushort),
                ("fAnyOperationsAborted", ctypes.c_bool),
                ("hNameMappings", ctypes.c_void_p),
                ("lpszProgressTitle", ctypes.c_wchar_p),
            ]

        FO_DELETE = 3
        FOF_SILENT = 0x0004
        FOF_NOCONFIRMATION = 0x0010
        FOF_ALLOWUNDO = 0x0040
        FOF_NOERRORUI = 0x0400

        # Batch in chunks to avoid overly long strings
        moved = 0
        for i in range(0, len(existing), 80):
            batch = existing[i:i + 80]
            p_from = "\0".join(batch) + "\0\0"
            op = SHFILEOPSTRUCTW()
            op.wFunc = FO_DELETE
            op.pFrom = p_from
            op.fFlags = FOF_ALLOWUNDO | FOF_NOCONFIRMATION | FOF_SILENT | FOF_NOERRORUI
            rc = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op))
            if rc == 0 and not op.fAnyOperationsAborted:
                moved += len(batch)
            else:
                errors.append(f"Windows Recycle Bin returned code {rc}")
        return moved, errors

    # Non-Windows fallback: do not permanently destroy silently
    errors.append("Recycle Bin API is Windows-only; please delete quarantine folders manually.")
    return 0, errors


def export_csv(res: ScanResult, path: str, dup_groups: list) -> None:
    dup_of: dict[str, str] = {}
    for g in dup_groups:
        for f in g.files:
            if f is not g.keep:
                dup_of[f.path] = ("exact copy of " if g.kind == "exact" else f"similar ({g.file_similarity_pct(f.path)}%) to ") + g.keep.rel
    with open(path, "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.writer(fh, delimiter=";")
        w.writerow([
            "Path", "Category", "Subcategory", "Smart Topic", "Size (bytes)", "Date", "Date source",
            "Camera", "Resolution", "Sharpness", "Duration", "GPS", "Protected Bundle", "Junk", "Duplicate",
        ])
        for f in res.files:
            w.writerow([
                f.rel, f.category, f.subcategory, f.doc_topic or "", f.size,
                f.best_date.strftime("%Y-%m-%d %H:%M"), f.date_source,
                f.camera or "", f.resolution,
                f"{f.sharpness:.1f}" if f.sharpness is not None else "",
                format_duration(f.duration),
                format_gps(f.gps_coords) or ("yes" if f.has_gps else ""),
                os.path.basename(f.bundle_path) if f.bundle_path else "",
                f.junk_reason or "", dup_of.get(f.path, ""),
            ])


def special_dirs(dest_root: str) -> list[str]:
    """Folders the scanner must ignore (our own quarantine & logs)."""
    return [os.path.join(dest_root, n) for n in (DUP_DIR, JUNK_DIR, LOG_DIR)]
