"""Resilience & job-control layer: manual pause/resume, automatic pause on drive
disconnect with seamless auto-resume on reconnect, retryable I/O handling,
friendly exception classification, and rotating diagnostic logging."""
from __future__ import annotations

import errno
import logging
import os
import sys
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime
from logging.handlers import RotatingFileHandler
from typing import Callable, Iterable

# Windows error codes indicating sudden drive / USB / network disconnect or I/O drop
_WIN_DISCONNECT_CODES = {
    15,    # ERROR_INVALID_DRIVE
    21,    # ERROR_NOT_READY
    31,    # ERROR_GEN_FAILURE
    55,    # ERROR_DEV_NOT_EXIST
    64,    # ERROR_NETNAME_DELETED
    67,    # ERROR_BAD_NET_NAME
    433,   # ERROR_NO_SUCH_DEVICE
    1006,  # ERROR_FILE_INVALID (volume externally altered)
    1117,  # ERROR_IO_DEVICE
    1167,  # ERROR_DEVICE_NOT_CONNECTED
    1231,  # ERROR_NETWORK_UNREACHABLE
    1392,  # ERROR_FILE_CORRUPT
}

# Windows transient lock / sharing violations worth a quick retry
_WIN_RETRY_CODES = {
    32,    # ERROR_SHARING_VIOLATION
    33,    # ERROR_LOCK_VIOLATION
    170,   # ERROR_BUSY
}

# Windows disk-full error codes
_WIN_DISK_FULL_CODES = {
    39,    # ERROR_HANDLE_DISK_FULL
    112,   # ERROR_DISK_FULL
}

_POSIX_DISCONNECT_ERRNOS = {
    getattr(errno, name, -1)
    for name in ("ENODEV", "ENXIO", "EIO", "ESTALE", "ESHUTDOWN", "ENETDOWN", "EHOSTUNREACH")
}

_POSIX_RETRY_ERRNOS = {
    getattr(errno, name, -1)
    for name in ("EBUSY", "EAGAIN", "ETIMEDOUT", "EWOULDBLOCK")
}

_LOGGER: logging.Logger | None = None


def log_dir() -> str:
    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    d = os.path.join(base, "DriveTidy")
    os.makedirs(d, exist_ok=True)
    return d


def get_logger() -> logging.Logger:
    """Return rotating diagnostic logger in %LOCALAPPDATA%/DriveTidy/drivetidy.log."""
    global _LOGGER
    if _LOGGER is not None:
        return _LOGGER
    logger = logging.getLogger("drivetidy")
    logger.setLevel(logging.INFO)
    if not logger.handlers:
        try:
            path = os.path.join(log_dir(), "drivetidy.log")
            fh = RotatingFileHandler(path, maxBytes=2 * 1024 * 1024, backupCount=3, encoding="utf-8")
            fh.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(message)s", "%Y-%m-%d %H:%M:%S"))
            logger.addHandler(fh)
        except Exception:
            logger.addHandler(logging.NullHandler())
    _LOGGER = logger
    return logger


class Cancelled(Exception):
    """Raised when a job is cancelled by the user."""


@dataclass
class ErrorEntry:
    timestamp: str
    severity: str       # "warning" | "error" | "recovered"
    category: str       # Friendly category e.g. "Permission denied", "Drive disconnected"
    action: str         # What DriveTidy was doing e.g. "Reading file", "Moving file"
    path: str
    message: str        # Plain-English explanation
    suggestion: str     # Actionable fix for the user
    raw: str = ""       # Technical error string


def volume_root(path: str) -> str:
    """Return the drive/volume root (e.g. 'E:\\' on Windows, or mount point on POSIX)."""
    if not path:
        return ""
    ab = os.path.abspath(path)
    drive, _tail = os.path.splitdrive(ab)
    if drive:
        return drive + os.sep
    # POSIX fallback: find deepest mount point
    cur = ab
    while cur and cur != os.path.dirname(cur):
        if os.path.ismount(cur):
            return cur
        cur = os.path.dirname(cur)
    return os.sep


def is_volume_online(path: str) -> bool:
    """Fast, safe check whether the drive/volume hosting `path` is connected and responsive."""
    if not path:
        return False
    vol = volume_root(path)
    if sys.platform.startswith("win") and vol and len(vol) >= 2 and vol[1] == ":":
        try:
            import ctypes
            dtype = ctypes.windll.kernel32.GetDriveTypeW(vol)
            if dtype in (0, 1):  # DRIVE_UNKNOWN / DRIVE_NO_ROOT_DIR
                return False
        except Exception:
            pass
    try:
        os.stat(vol)
        return True
    except OSError:
        return False


def is_path_accessible(path: str, must_exist: bool = True) -> bool:
    """Check whether a watched root/destination path is online and reachable."""
    if not path:
        return False
    if not is_volume_online(path):
        return False
    if not must_exist:
        return True
    try:
        os.stat(path)
        return True
    except OSError:
        return False


def is_disk_full_error(exc: BaseException) -> bool:
    if isinstance(exc, OSError):
        winerr = getattr(exc, "winerror", None)
        if winerr in _WIN_DISK_FULL_CODES:
            return True
        if getattr(exc, "errno", None) == errno.ENOSPC:
            return True
    return False


def is_retryable_error(exc: BaseException) -> bool:
    if isinstance(exc, OSError):
        winerr = getattr(exc, "winerror", None)
        if winerr in _WIN_RETRY_CODES:
            return True
        if getattr(exc, "errno", None) in _POSIX_RETRY_ERRNOS:
            return True
    return False


def is_disconnect_error(exc: BaseException, watched_paths: Iterable[tuple[str, bool]] = ()) -> bool:
    """Return True if `exc` indicates a drive/USB disconnect or if any watched drive went offline."""
    if isinstance(exc, OSError):
        winerr = getattr(exc, "winerror", None)
        if winerr in _WIN_DISCONNECT_CODES:
            return True
        if getattr(exc, "errno", None) in _POSIX_DISCONNECT_ERRNOS:
            return True
    # Also check whether any watched path/volume vanished simultaneously (e.g. FileNotFoundError/PermissionError on sudden unplug)
    for path, must_exist in watched_paths:
        if not is_path_accessible(path, must_exist=must_exist):
            return True
    return False


def classify_error(exc: BaseException, path: str = "", action: str = "Processing file") -> ErrorEntry:
    """Translate raw Python/Win32 exceptions into clear, user-friendly diagnostics."""
    now = datetime.now().strftime("%H:%M:%S")
    raw = f"{type(exc).__name__}: {exc}"
    winerr = getattr(exc, "winerror", None) if isinstance(exc, OSError) else None
    err_no = getattr(exc, "errno", None) if isinstance(exc, OSError) else None

    if is_disk_full_error(exc):
        return ErrorEntry(
            timestamp=now, severity="error", category="Destination drive full", action=action, path=path,
            message="There is not enough free space left on the destination drive.",
            suggestion="Free up disk space on the target drive or switch from Copy mode to Move mode.",
            raw=raw,
        )

    if winerr in _WIN_DISCONNECT_CODES or err_no in _POSIX_DISCONNECT_ERRNOS:
        return ErrorEntry(
            timestamp=now, severity="warning", category="Drive disconnected / I/O error", action=action, path=path,
            message="The storage device stopped responding or was unplugged during the operation.",
            suggestion="Check the USB cable/port and reconnect the drive to resume safely.",
            raw=raw,
        )

    if winerr in _WIN_RETRY_CODES or err_no in _POSIX_RETRY_ERRNOS:
        return ErrorEntry(
            timestamp=now, severity="warning", category="File in use", action=action, path=path,
            message="Another program or background service is currently holding this file open.",
            suggestion="Close any app previewing or editing this file, then retry.",
            raw=raw,
        )

    if isinstance(exc, PermissionError) or winerr == 5 or err_no == errno.EACCES:
        return ErrorEntry(
            timestamp=now, severity="warning", category="Permission denied", action=action, path=path,
            message="Windows denied access to this file or folder.",
            suggestion="Check folder permissions or read-only flags; system-protected folders can be safely skipped.",
            raw=raw,
        )

    if winerr == 206 or err_no == errno.ENAMETOOLONG:
        return ErrorEntry(
            timestamp=now, severity="warning", category="Path too long", action=action, path=path,
            message="The full folder + filename exceeds Windows path length limits.",
            suggestion="Choose a shorter destination root (e.g. E:\\Tidy) or shorten nested folder names.",
            raw=raw,
        )

    if isinstance(exc, FileExistsError) or winerr in (80, 183) or err_no == errno.EEXIST:
        return ErrorEntry(
            timestamp=now, severity="warning", category="Target already exists", action=action, path=path,
            message="A file already exists at the destination path, so DriveTidy refused to overwrite it.",
            suggestion="Refresh the preview plan or inspect the destination folder.",
            raw=raw,
        )

    if isinstance(exc, FileNotFoundError) or winerr in (2, 3) or err_no == errno.ENOENT:
        return ErrorEntry(
            timestamp=now, severity="warning", category="File no longer found", action=action, path=path,
            message="The file or folder disappeared before DriveTidy could access it.",
            suggestion="It may have been moved or deleted externally. Re-analyze the drive to refresh.",
            raw=raw,
        )

    if isinstance(exc, MemoryError):
        return ErrorEntry(
            timestamp=now, severity="error", category="Low memory", action=action, path=path,
            message="Not enough RAM available to inspect this oversized file.",
            suggestion="Close heavy applications or skip huge uncompressed files.",
            raw=raw,
        )

    return ErrorEntry(
        timestamp=now, severity="error", category="Unexpected I/O issue", action=action, path=path,
        message=str(exc) or type(exc).__name__,
        suggestion="DriveTidy skipped this item safely so the rest of your drive can finish. See log for details.",
        raw=raw,
    )


class JobControl:
    """Thread-safe pause/resume, auto-pause on drive disconnect, auto-resume on
    reconnect, retryable I/O handling, and structured error reporting.

    Backward compatible with code that checks `.is_set()` / `.set()` as a cancel Event.
    """

    def __init__(
        self,
        watched_paths: list[tuple[str, bool]] | None = None,
        auto_resume: bool = True,
        on_state: Callable[[str, str, str], None] | None = None,
        on_error: Callable[[ErrorEntry], None] | None = None,
        on_pause_hook: Callable[[], None] | None = None,
        check_interval: float = 0.35,
        reconnect_settle: float = 0.9,
        health_probe: Callable[[str, bool], bool] | None = None,
    ):
        self.cancel_event = threading.Event()
        self._pause_event = threading.Event()
        self._lock = threading.Lock()
        self.watched_paths: list[tuple[str, bool]] = list(watched_paths or [])
        self.auto_resume = auto_resume
        self.on_state = on_state
        self.on_error = on_error
        self.on_pause_hook = on_pause_hook
        self._check_interval = check_interval
        self._reconnect_settle = reconnect_settle
        self._health_probe = health_probe or is_path_accessible

        self._state = "running"          # running | paused | disconnected | disk_full | cancelled
        self._pause_reason = ""          # "" | user | disconnected | disk_full
        self._pause_detail = ""
        self._last_check = 0.0
        self.errors: list[ErrorEntry] = []
        self.disconnect_recoveries = 0

    # --- Event-like compatibility so existing `cancel.is_set()` works seamlessly
    def is_set(self) -> bool:
        return self.cancel_event.is_set()

    def set(self) -> None:
        self.cancel()

    @property
    def state(self) -> str:
        with self._lock:
            return self._state

    @property
    def is_paused(self) -> bool:
        return self._pause_event.is_set()

    @property
    def pause_reason(self) -> str:
        with self._lock:
            return self._pause_reason

    @property
    def pause_detail(self) -> str:
        with self._lock:
            return self._pause_detail

    def add_watch(self, path: str, must_exist: bool = True) -> None:
        if not path:
            return
        norm = os.path.abspath(path)
        with self._lock:
            for p, _m in self.watched_paths:
                if os.path.normcase(p) == os.path.normcase(norm):
                    return
            self.watched_paths.append((norm, must_exist))

    def _emit_state(self, state: str, reason: str, detail: str) -> None:
        if self.on_state:
            try:
                self.on_state(state, reason, detail)
            except Exception:
                pass

    def record_error(self, entry: ErrorEntry) -> None:
        with self._lock:
            self.errors.append(entry)
        get_logger().warning("[%s] %s (%s): %s", entry.category, entry.action, entry.path, entry.raw or entry.message)
        if self.on_error:
            try:
                self.on_error(entry)
            except Exception:
                pass

    def _missing_watched(self) -> str | None:
        for path, must_exist in list(self.watched_paths):
            if not self._health_probe(path, must_exist):
                return path
        return None

    def pause(self, reason: str = "user", detail: str = "") -> None:
        should_emit = False
        with self._lock:
            if self.cancel_event.is_set():
                return
            if not self._pause_event.is_set() or self._pause_reason != reason:
                self._pause_event.set()
                self._pause_reason = reason
                self._pause_detail = detail
                self._state = reason if reason in ("disconnected", "disk_full") else "paused"
                should_emit = True
        if should_emit:
            get_logger().info("Job paused (%s): %s", reason, detail)
            if self.on_pause_hook:
                try:
                    self.on_pause_hook()
                except Exception:
                    pass
            self._emit_state(self._state, reason, detail)

    def resume(self) -> tuple[bool, str]:
        """Resume a paused job. Returns (ok, message)."""
        if self.cancel_event.is_set():
            return False, "Job was already cancelled."
        missing = self._missing_watched()
        if missing:
            vol = volume_root(missing) or missing
            return False, f"Drive {vol} is still not reachable. Reconnect it and try again."
        was_disconnected = False
        with self._lock:
            if not self._pause_event.is_set():
                return True, "Already running."
            was_disconnected = self._pause_reason == "disconnected"
            if was_disconnected:
                self.disconnect_recoveries += 1
            self._pause_reason = ""
            self._pause_detail = ""
            self._state = "running"
            self._pause_event.clear()
        get_logger().info("Job resumed%s", " after drive reconnect" if was_disconnected else "")
        if was_disconnected:
            self.record_error(ErrorEntry(
                timestamp=datetime.now().strftime("%H:%M:%S"),
                severity="recovered",
                category="Recovered after reconnect",
                action="Drive watchdog",
                path=self.watched_paths[0][0] if self.watched_paths else "",
                message="Drive came back online — job resumed cleanly from the exact interruption point.",
                suggestion="No action needed.",
            ))
        self._emit_state("running", "resumed", "Resumed after drive reconnect" if was_disconnected else "Resumed by user")
        return True, "Resumed."

    def cancel(self) -> None:
        self.cancel_event.set()
        with self._lock:
            self._state = "cancelled"
        self._pause_event.clear()
        self._emit_state("cancelled", "cancelled", "Cancelled by user")

    def checkpoint(self, current_item: str = "", force_probe: bool = False) -> None:
        """Called inside worker loops to honor cancel, manual pause, and auto-pause on disconnect."""
        if self.cancel_event.is_set():
            raise Cancelled()

        # Periodic lightweight health probe on watched drives
        now = time.monotonic()
        if self.watched_paths and not self._pause_event.is_set():
            if force_probe or (now - self._last_check >= self._check_interval):
                self._last_check = now
                missing = self._missing_watched()
                if missing:
                    vol = volume_root(missing) or missing
                    detail = f"Lost connection to {vol}" + (f" while accessing {current_item}" if current_item else "")
                    self.pause(reason="disconnected", detail=detail)

        # Wait loop while paused (manual, disconnected, or disk_full)
        if self._pause_event.is_set():
            reconnected_since: float | None = None
            while self._pause_event.is_set():
                if self.cancel_event.is_set():
                    raise Cancelled()
                if self.pause_reason == "disconnected" and self.auto_resume:
                    missing = self._missing_watched()
                    if missing is None:
                        if reconnected_since is None:
                            reconnected_since = time.monotonic()
                            self._emit_state("reconnecting", "disconnected", "Drive detected! Settling connection before resuming…")
                        elif time.monotonic() - reconnected_since >= self._reconnect_settle:
                            ok, _ = self.resume()
                            if ok:
                                break
                    else:
                        reconnected_since = None
                time.sleep(0.18)

        if self.cancel_event.is_set():
            raise Cancelled()

    def handle_io_error(
        self,
        exc: BaseException,
        path: str,
        action: str,
        attempt: int = 0,
        max_retries: int = 2,
        pause_on_disk_full: bool = False,
    ) -> bool:
        """Classify an I/O exception and decide whether the caller should retry.

        Returns True when the caller should retry the exact same operation
        (e.g. after auto-pausing for a disconnected drive and waiting for reconnect,
        or after a brief backoff on a locked file).
        Returns False when the error is non-recoverable and has been recorded.
        """
        if self.cancel_event.is_set():
            raise Cancelled()

        # 1. Disk full during copy/write: pause so user can free space instead of failing thousands of files
        if pause_on_disk_full and is_disk_full_error(exc):
            entry = classify_error(exc, path, action)
            self.record_error(entry)
            self.pause(reason="disk_full", detail=f"Destination drive is full while {action.lower()} {os.path.basename(path)}")
            self.checkpoint(current_item=os.path.basename(path))
            return True

        # 2. Sudden drive disconnect / USB unplug
        if is_disconnect_error(exc, self.watched_paths) or self._missing_watched() is not None:
            missing = self._missing_watched() or path
            vol = volume_root(missing) or missing
            self.pause(
                reason="disconnected",
                detail=f"Drive {vol} disconnected during {action.lower()}: {os.path.basename(path)}",
            )
            self.checkpoint(current_item=os.path.basename(path))
            return True  # Drive is back online -> retry this exact file!

        # 3. Transient file lock (Explorer preview / antivirus): short backoff retry
        if is_retryable_error(exc) and attempt < max_retries:
            delay = 0.25 * (attempt + 1)
            end = time.monotonic() + delay
            while time.monotonic() < end:
                self.checkpoint(current_item=os.path.basename(path))
                time.sleep(0.05)
            return True

        # 4. Non-recoverable per-file error: log cleanly & continue job
        self.record_error(classify_error(exc, path, action))
        return False


def ensure_control(cancel_or_control) -> JobControl:
    """Wrap a plain threading.Event or None into a JobControl for uniform internal usage."""
    if isinstance(cancel_or_control, JobControl):
        return cancel_or_control
    ctrl = JobControl()
    if isinstance(cancel_or_control, threading.Event):
        ctrl.cancel_event = cancel_or_control
    return ctrl
