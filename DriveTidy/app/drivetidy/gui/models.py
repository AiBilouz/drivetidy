"""Virtualized Qt table models for Smart File Explorer and Dry-Run Plan Preview."""
from __future__ import annotations

import os
from datetime import datetime

from PySide6.QtCore import QAbstractTableModel, QModelIndex, Qt
from PySide6.QtGui import QColor

from .. import organizer
from ..categories import CATEGORY_COLORS
from ..scanner import FileRecord, human_size


class FileExplorerModel(QAbstractTableModel):
    HEAD = ["File", "Folder", "Category / Topic", "Size", "Date", "Details", "Status"]

    def __init__(self, parent=None):
        super().__init__(parent)
        self.files: list[FileRecord] = []
        self.dup_paths: set[str] = set()

    def set_files(self, files: list[FileRecord], dup_paths: set[str] | None = None) -> None:
        self.beginResetModel()
        self.files = files
        if dup_paths is not None:
            self.dup_paths = dup_paths
        self.endResetModel()

    def file_at(self, row: int) -> FileRecord | None:
        if 0 <= row < len(self.files):
            return self.files[row]
        return None

    def rowCount(self, parent=QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self.files)

    def columnCount(self, parent=QModelIndex()) -> int:
        return len(self.HEAD)

    def headerData(self, section: int, orientation: Qt.Orientation, role=Qt.DisplayRole):
        if role == Qt.DisplayRole and orientation == Qt.Horizontal:
            return self.HEAD[section]
        return None

    def data(self, idx: QModelIndex, role=Qt.DisplayRole):
        if not idx.isValid():
            return None
        f = self.files[idx.row()]
        c = idx.column()

        if role == Qt.DisplayRole:
            if c == 0:
                return f.name
            if c == 1:
                return f.folder or "(drive root)"
            if c == 2:
                if f.junk_reason:
                    return f"Junk › {f.junk_reason}"
                if f.doc_topic:
                    return f"Documents › {f.doc_topic}"
                return f"{f.category} › {f.subcategory}"
            if c == 3:
                return human_size(f.size)
            if c == 4:
                return f.best_date.strftime("%Y-%m-%d")
            if c == 5:
                parts = []
                if f.resolution:
                    parts.append(f.resolution)
                if f.sharpness is not None:
                    parts.append(f"Sharp {f.sharpness:.0f}" + (" (blur)" if f.is_blurry else ""))
                if f.duration_text:
                    parts.append(f.duration_text)
                if f.camera:
                    parts.append(f.camera)
                if f.artist:
                    parts.append(f"{f.artist}" + (f" – {f.album}" if f.album else ""))
                if f.pages:
                    parts.append(f"{f.pages}p")
                if f.has_gps:
                    parts.append("GPS")
                return " · ".join(parts)
            if c == 6:
                if f.excluded:
                    return "Excluded"
                if f.bundle_path:
                    return "Protected bundle"
                if f.path in self.dup_paths:
                    return "Duplicate"
                if f.junk_reason:
                    return "Junk"
                return "Active"

        if role == Qt.TextAlignmentRole and c == 3:
            return Qt.AlignRight | Qt.AlignVCenter

        if role == Qt.ForegroundRole:
            if c == 2:
                col = CATEGORY_COLORS.get("Junk" if f.junk_reason else f.category)
                if col:
                    return QColor(col)
            if c == 6:
                if f.excluded:
                    return QColor("#94A3B8")
                if f.bundle_path:
                    return QColor("#A78BFA")
                if f.path in self.dup_paths:
                    return QColor("#FBBF24")
                if f.junk_reason:
                    return QColor("#94A3B8")
                return QColor("#4ADE80")

        if role == Qt.ToolTipRole:
            tip = f"{f.path}\n{human_size(f.size)} · {f.best_date:%Y-%m-%d %H:%M} ({f.date_source})"
            if f.gps_coords:
                tip += f"\nGPS: {f.gps_text}"
            if f.bundle_path:
                tip += f"\nBundle: {f.bundle_path}"
            return tip

        return None


class PlanModel(QAbstractTableModel):
    HEAD = ["Action", "File / Folder", "From", "To", "Reason", "Size"]
    COLORS = {
        "organize": "#60A5FA",
        "duplicate": "#FBBF24",
        "junk": "#94A3B8",
        "bundle": "#A78BFA",
    }

    def __init__(self, parent=None):
        super().__init__(parent)
        self.all_items: list[organizer.PlanItem] = []
        self.items: list[organizer.PlanItem] = []
        self.root = ""
        self.dest = ""

    def set_items(self, items: list[organizer.PlanItem], root: str, dest: str) -> None:
        self.all_items = items
        self.root = root
        self.dest = dest
        self.apply_filter("", "all")

    def apply_filter(self, query: str, kind: str) -> None:
        q = query.strip().lower()
        self.beginResetModel()
        out = []
        for it in self.all_items:
            if kind != "all" and it.kind != kind:
                continue
            if q and q not in it.src.lower() and q not in it.dst.lower() and q not in it.reason.lower():
                continue
            out.append(it)
        self.items = out
        self.endResetModel()

    def rowCount(self, parent=QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self.items)

    def columnCount(self, parent=QModelIndex()) -> int:
        return len(self.HEAD)

    def headerData(self, section: int, orientation: Qt.Orientation, role=Qt.DisplayRole):
        if role == Qt.DisplayRole and orientation == Qt.Horizontal:
            return self.HEAD[section]
        return None

    def data(self, idx: QModelIndex, role=Qt.DisplayRole):
        if not idx.isValid():
            return None
        it = self.items[idx.row()]
        c = idx.column()
        if role == Qt.DisplayRole:
            if c == 0:
                return {
                    "organize": "Organize",
                    "duplicate": "→ Duplicates",
                    "junk": "→ Junk",
                    "bundle": "Move bundle",
                }.get(it.kind, it.kind)
            if c == 1:
                return os.path.basename(it.src) + ("/" if it.is_bundle else "")
            if c == 2:
                try:
                    return os.path.dirname(os.path.relpath(it.src, self.root)) or "(drive root)"
                except ValueError:
                    return os.path.dirname(it.src)
            if c == 3:
                try:
                    rel = os.path.relpath(it.dst, self.dest)
                    return rel if it.is_bundle else (os.path.dirname(rel) or "(dest root)")
                except ValueError:
                    return os.path.dirname(it.dst)
            if c == 4:
                return it.reason
            if c == 5:
                return human_size(it.size)
        if role == Qt.TextAlignmentRole and c == 5:
            return Qt.AlignRight | Qt.AlignVCenter
        if role == Qt.ForegroundRole and c == 0:
            return QColor(self.COLORS.get(it.kind, "#CBD5E1"))
        if role == Qt.ToolTipRole:
            return f"{it.src}\n→ {it.dst}"
        return None
