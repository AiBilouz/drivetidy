"""DriveTidy portable entry point (started by DriveTidy.exe)."""
from __future__ import annotations

import os
import sys
import threading
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)


def _log_dir() -> str:
    d = os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"), "DriveTidy")
    os.makedirs(d, exist_ok=True)
    return d


def _fatal(text: str, title: str = "DriveTidy — Unexpected Error") -> None:
    path = os.path.join(_log_dir(), "error.log")
    try:
        with open(path, "a", encoding="utf-8") as fh:
            fh.write(text + "\n" + "=" * 60 + "\n")
    except OSError:
        pass
    try:
        import ctypes
        msg = (
            "DriveTidy encountered an unexpected error.\n\n"
            f"{text[-1100:]}\n\n"
            f"Full details were saved to:\n{path}"
        )
        ctypes.windll.user32.MessageBoxW(None, msg, title, 0x10)
    except Exception:
        pass


def _hook(t, v, tb) -> None:
    if issubclass(t, KeyboardInterrupt):
        sys.__excepthook__(t, v, tb)
        return
    formatted = "".join(traceback.format_exception(t, v, tb))
    try:
        from drivetidy.resilience import get_logger
        get_logger().critical("Uncaught exception:\n%s", formatted)
    except Exception:
        pass
    _fatal(formatted)


def _thread_hook(args: threading.ExceptHookArgs) -> None:
    if args.exc_type is SystemExit:
        return
    formatted = "".join(traceback.format_exception(args.exc_type, args.exc_value, args.exc_traceback))
    try:
        from drivetidy.resilience import get_logger
        get_logger().error("Uncaught thread exception in %s:\n%s", getattr(args.thread, "name", "?"), formatted)
    except Exception:
        pass


sys.excepthook = _hook
threading.excepthook = _thread_hook

if sys.stderr is None:  # pythonw has no console
    try:
        sys.stdout = sys.stderr = open(os.path.join(_log_dir(), "output.log"), "w", encoding="utf-8")
    except OSError:
        pass

try:
    from drivetidy.gui.app import main
except Exception:
    _fatal("DriveTidy could not start:\n\n" + traceback.format_exc(), "DriveTidy — Startup Error")
    sys.exit(1)

if __name__ == "__main__":
    main()
