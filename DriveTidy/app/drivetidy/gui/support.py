"""GUI helpers: background worker, async thumbnail loader, drive listing, file reveal/open."""
from __future__ import annotations

import inspect
import os
import shutil
import string
import subprocess
import sys
import traceback
from collections import OrderedDict
from dataclasses import dataclass

from PySide6.QtCore import QObject, QRunnable, QSize, Qt, QThread, QThreadPool, Signal
from PySide6.QtGui import QImage, QImageReader, QPixmap

from ..resilience import Cancelled, ErrorEntry, JobControl, classify_error, get_logger


@dataclass
class DriveInfo:
    path: str
    label: str
    kind: str
    used: int = 0
    total: int = 0
    free: int = 0
    is_removable: bool = False


class Worker(QObject):
    progress = Signal(str, int, int, str)
    state_changed = Signal(str, str, str)     # state, reason, detail
    issue_recorded = Signal(object)           # ErrorEntry
    done = Signal(object)
    failed = Signal(str, str)                 # friendly_summary, technical_details

    def __init__(self, fn, *args, watched_paths: list[tuple[str, bool]] | None = None, auto_resume: bool = True, **kwargs):
        super().__init__()
        self.fn, self.args, self.kwargs = fn, args, kwargs
        self.control = JobControl(
            watched_paths=watched_paths,
            auto_resume=auto_resume,
            on_state=self._emit_state,
            on_error=self._emit_error,
        )
        # Backwards-compatible alias
        self.cancel = self.control

    def run(self):
        try:
            sig = inspect.signature(self.fn)
            kw = dict(self.kwargs)
            if "progress" in sig.parameters:
                kw["progress"] = self._emit
            if "control" in sig.parameters:
                kw["control"] = self.control
            if "cancel" in sig.parameters:
                kw["cancel"] = self.control
            res = self.fn(*self.args, **kw)
            self.done.emit(res)
        except Cancelled:
            self.failed.emit("__cancelled__", "")
        except Exception as e:  # noqa: BLE001
            tb = traceback.format_exc()
            entry = classify_error(e, "", "Running background job")
            self.control.record_error(entry)
            get_logger().exception("Unhandled worker error: %s", e)
            self.failed.emit(f"{entry.category}: {entry.message}\n\nSuggestion: {entry.suggestion}", tb)

    def _emit(self, phase, done, total, msg):
        self.progress.emit(phase, done, total, msg)

    def _emit_state(self, state: str, reason: str, detail: str):
        self.state_changed.emit(state, reason, detail)

    def _emit_error(self, entry: ErrorEntry):
        self.issue_recorded.emit(entry)


def drive_signature() -> tuple:
    """Fast lightweight signature of currently mounted drives for hot-plug detection."""
    if sys.platform.startswith("win"):
        try:
            import ctypes
            return (int(ctypes.windll.kernel32.GetLogicalDrives()),)
        except Exception:
            return ()
    bases = ["/Volumes"] if sys.platform == "darwin" else [
        f"/media/{os.environ.get('USER', '')}", f"/run/media/{os.environ.get('USER', '')}", "/media", "/mnt"
    ]
    found = []
    for b in bases:
        if os.path.isdir(b):
            try:
                found.extend(sorted(os.listdir(b)))
            except OSError:
                pass
    return tuple(found)


def start_worker(parent, worker: Worker) -> QThread:
    th = QThread(parent)
    worker.moveToThread(th)
    th.started.connect(worker.run)
    worker.done.connect(th.quit)
    worker.failed.connect(th.quit)
    th.finished.connect(th.deleteLater)
    th.start()
    return th


def list_drives() -> list[DriveInfo]:
    """Return detected drives with USB/removable volumes sorted first."""
    from ..scanner import human_size

    out: list[DriveInfo] = []
    if sys.platform.startswith("win"):
        import ctypes
        k32 = ctypes.windll.kernel32
        mask = k32.GetLogicalDrives()
        kinds = {2: "USB / removable", 3: "Local disk", 4: "Network", 5: "CD/DVD"}
        for i, letter in enumerate(string.ascii_uppercase):
            if not mask & (1 << i):
                continue
            root = f"{letter}:\\"
            t = k32.GetDriveTypeW(root)
            if t in (4, 5):
                continue
            name = ctypes.create_unicode_buffer(261)
            k32.GetVolumeInformationW(root, name, 261, None, None, None, None, 0)
            vol = name.value or kinds.get(t, "Drive")
            kind = kinds.get(t, "Drive")
            used = total = free = 0
            free_txt = ""
            try:
                u = shutil.disk_usage(root)
                used, total, free = u.used, u.total, u.free
                free_txt = f", {human_size(free)} free of {human_size(total)}"
            except OSError:
                pass
            out.append(DriveInfo(
                path=root,
                label=f"{letter}:  {vol}  ({kind}{free_txt})",
                kind=kind,
                used=used,
                total=total,
                free=free,
                is_removable=(t == 2),
            ))
        out.sort(key=lambda d: (not d.is_removable, d.path == "C:\\", d.path))
    else:
        bases = ["/Volumes"] if sys.platform == "darwin" else [
            f"/media/{os.environ.get('USER', '')}", f"/run/media/{os.environ.get('USER', '')}", "/media", "/mnt"
        ]
        seen = set()
        for b in bases:
            if os.path.isdir(b):
                for n in sorted(os.listdir(b)):
                    p = os.path.join(b, n)
                    if os.path.isdir(p) and p not in seen and n != "Macintosh HD":
                        seen.add(p)
                        used = total = free = 0
                        free_txt = ""
                        try:
                            u = shutil.disk_usage(p)
                            used, total, free = u.used, u.total, u.free
                            free_txt = f", {human_size(free)} free of {human_size(total)}"
                        except OSError:
                            pass
                        out.append(DriveInfo(
                            path=p, label=f"{n}  ({p}{free_txt})", kind="External",
                            used=used, total=total, free=free, is_removable=True,
                        ))
    return out


def disk_usage_for(path: str) -> tuple[int, int, int] | None:
    """Return (used, total, free) for path or its nearest existing parent."""
    if not path:
        return None
    cur = os.path.abspath(path)
    while cur:
        if os.path.exists(cur):
            try:
                u = shutil.disk_usage(cur)
                return (u.used, u.total, u.free)
            except OSError:
                return None
        parent = os.path.dirname(cur)
        if parent == cur:
            break
        cur = parent
    return None


def load_image(path: str, box: QSize) -> QImage | None:
    """Thread-safe image loader returning QImage (suitable for worker threads)."""
    r = QImageReader(path)
    r.setAutoTransform(True)
    sz = r.size()
    if sz.isValid():
        r.setScaledSize(sz.scaled(box, Qt.KeepAspectRatio))
    img = r.read()
    if img.isNull():
        try:  # HEIC / RAW / exotic formats through Pillow
            from PIL import Image, ImageOps
            from .. import metadata  # noqa: F401  (registers HEIF opener)
            with Image.open(path) as im:
                im = ImageOps.exif_transpose(im)
                im.thumbnail((box.width(), box.height()))
                im = im.convert("RGBA")
                data = im.tobytes("raw", "RGBA")
                img = QImage(data, im.width, im.height, QImage.Format_RGBA8888).copy()
        except Exception:
            return None
    return img if not img.isNull() else None


def load_pixmap(path: str, box: QSize) -> QPixmap | None:
    img = load_image(path, box)
    return QPixmap.fromImage(img) if img is not None else None


class _ThumbSignal(QObject):
    ready = Signal(str, object)  # path, QImage | None


class _ThumbJob(QRunnable):
    def __init__(self, path: str, box: QSize, sig: _ThumbSignal):
        super().__init__()
        self.path = path
        self.box = box
        self.sig = sig

    def run(self):
        img = load_image(self.path, self.box)
        self.sig.ready.emit(self.path, img)


class ThumbnailManager(QObject):
    """Non-blocking LRU-cached thumbnail loader for smooth image previews."""
    loaded = Signal(str, QPixmap)

    def __init__(self, parent=None, max_cache: int = 80):
        super().__init__(parent)
        self._cache: OrderedDict[tuple[str, int, int], QPixmap] = OrderedDict()
        self._max_cache = max_cache
        self._pool = QThreadPool(self)
        self._pool.setMaxThreadCount(3)
        self._inflight: set[tuple[str, int, int]] = set()

    def request(self, path: str, box: QSize) -> QPixmap | None:
        key = (path, box.width(), box.height())
        if key in self._cache:
            self._cache.move_to_end(key)
            return self._cache[key]
        if key in self._inflight:
            return None
        self._inflight.add(key)
        sig = _ThumbSignal()

        def on_ready(p: str, img):
            self._inflight.discard(key)
            pm = QPixmap.fromImage(img) if img is not None else QPixmap()
            if not pm.isNull():
                self._cache[key] = pm
                self._cache.move_to_end(key)
                while len(self._cache) > self._max_cache:
                    self._cache.popitem(last=False)
            self.loaded.emit(p, pm)
            sig.deleteLater()

        sig.ready.connect(on_ready)
        self._pool.start(_ThumbJob(path, box, sig))
        return None


def reveal(path: str) -> None:
    try:
        if sys.platform.startswith("win"):
            if os.path.isfile(path):
                subprocess.Popen(["explorer", "/select,", os.path.normpath(path)])
            else:
                os.startfile(path)  # type: ignore[attr-defined]
        elif sys.platform == "darwin":
            subprocess.Popen(["open", "-R", path] if os.path.isfile(path) else ["open", path])
        else:
            subprocess.Popen(["xdg-open", os.path.dirname(path) if os.path.isfile(path) else path])
    except Exception:
        pass


def open_file(path: str) -> None:
    try:
        if sys.platform.startswith("win"):
            os.startfile(path)  # type: ignore[attr-defined]
        elif sys.platform == "darwin":
            subprocess.Popen(["open", path])
        else:
            subprocess.Popen(["xdg-open", path])
    except Exception:
        pass
