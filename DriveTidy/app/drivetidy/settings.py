"""Persistent user settings stored in %LOCALAPPDATA%/DriveTidy/settings.json."""
from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field


def _config_path() -> str:
    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    folder = os.path.join(base, "DriveTidy")
    os.makedirs(folder, exist_ok=True)
    return os.path.join(folder, "settings.json")


@dataclass
class UserSettings:
    theme: str = "dark"                   # dark | light
    accordion_focus_mode: bool = False    # True = single-open accordion at a time
    similarity_threshold: int = 6         # dHash Hamming distance (2..12)
    detect_bundles: bool = True
    find_similar: bool = True
    use_index_cache: bool = True
    auto_resume_on_reconnect: bool = True
    keep_strategy: str = "smart"
    exclude_names: list[str] = field(default_factory=list)
    custom_rules: list[dict] = field(default_factory=list)
    recent_roots: list[str] = field(default_factory=list)

    def add_recent_root(self, path: str) -> None:
        norm = os.path.abspath(path)
        self.recent_roots = [norm] + [p for p in self.recent_roots if os.path.normcase(p) != os.path.normcase(norm)]
        self.recent_roots = self.recent_roots[:8]


def load_settings() -> UserSettings:
    path = _config_path()
    if not os.path.isfile(path):
        return UserSettings()
    try:
        with open(path, encoding="utf-8") as fh:
            raw = json.load(fh)
        s = UserSettings()
        for k, v in raw.items():
            if hasattr(s, k):
                setattr(s, k, v)
        s.similarity_threshold = max(2, min(14, int(s.similarity_threshold)))
        if s.theme not in ("dark", "light"):
            s.theme = "dark"
        return s
    except Exception:
        return UserSettings()


def save_settings(settings: UserSettings) -> None:
    try:
        path = _config_path()
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(asdict(settings), fh, ensure_ascii=False, indent=2)
        os.replace(tmp, path)
    except Exception:
        pass
