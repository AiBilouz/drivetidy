"""File-type knowledge: extension -> (category, subcategory), smart document topics,
project/app bundle markers, and junk detection."""
from __future__ import annotations

import os
import re

_MAP: dict[str, tuple[str, str]] = {}


def _reg(category: str, sub: str, exts: str) -> None:
    for e in exts.split():
        _MAP[e] = (category, sub)


# Images
_reg("Photos", "Images", "jpg jpeg jpe jfif png heic heif webp gif bmp tif tiff avif jp2 jxl ico")
_reg("Photos", "RAW", "cr2 cr3 crw nef nrw arw srf sr2 dng orf rw2 raf srw pef rwl 3fr erf kdc mrw x3f iiq")
# Video
_reg("Videos", "Videos", "mp4 m4v mov avi mkv wmv flv webm mpg mpeg m2ts mts ts 3gp 3g2 vob ogv f4v asf rmvb")
# Audio
_reg("Music", "Audio", "mp3 m4a aac flac wav wma ogg oga opus aiff aif alac ape mid midi mka")
_reg("Music", "Voice notes", "amr ptt qcp")
# Documents
_reg("Documents", "PDF", "pdf")
_reg("Documents", "Word", "doc docx docm dot dotx odt rtf pages wps")
_reg("Documents", "Spreadsheets", "xls xlsx xlsm xlsb csv tsv ods numbers")
_reg("Documents", "Presentations", "ppt pptx pptm pps ppsx odp key")
_reg("Documents", "Text", "txt md markdown log nfo rst org")
_reg("Documents", "eBooks", "epub mobi azw azw3 fb2 djvu cbz cbr")
# Medical / dental imaging
_reg("Medical imaging", "DICOM", "dcm dicom ima")
_reg("Medical imaging", "STL & scans", "stl ply")
# Design / 3D
_reg("Design", "Graphics", "psd psb ai eps svg indd xd fig sketch cdr afdesign afphoto xcf kra")
_reg("Design", "3D & CAD", "obj fbx blend 3ds dae dwg dxf skp step stp iges igs gltf glb 3mf")
# Archives
_reg("Archives", "Archives", "zip rar 7z tar gz tgz bz2 xz cab zst lz4")
_reg("Archives", "Disk images", "iso img dmg vhd vhdx vmdk qcow2")
# Software
_reg("Software", "Installers", "exe msi msix appx apk xapk pkg deb rpm appimage")
# Code
_reg(
    "Code",
    "Source",
    "py pyw php js mjs cjs ts jsx tsx html htm css scss sass less json jsonc xml yml yaml "
    "sql sh bash zsh bat cmd ps1 psm1 c cpp cc cxx h hpp cs java kt kts go rs rb swift vue "
    "svelte dart lua r m pl ini cfg toml env dockerfile",
)
# Fonts
_reg("Fonts", "Fonts", "ttf otf woff woff2 fon eot")
# Data/email
_reg("Email & contacts", "Email", "eml msg pst ost mbox vcf ics")
_reg("Databases", "Databases", "db sqlite sqlite3 mdb accdb sqlitedb parquet")

CATEGORY_ORDER = [
    "Photos", "Videos", "Music", "Documents", "Medical imaging", "Design",
    "Archives", "Software", "Code", "Fonts", "Email & contacts", "Databases", "Other",
]

CATEGORY_COLORS = {
    "Photos": "#5B84A8",
    "Videos": "#B85D4E",
    "Music": "#89729E",
    "Documents": "#4E8E6E",
    "Medical imaging": "#4A8D94",
    "Design": "#AA667B",
    "Archives": "#C48A3B",
    "Software": "#BC6E47",
    "Code": "#6D7888",
    "Fonts": "#668799",
    "Email & contacts": "#568B78",
    "Databases": "#B37D50",
    "Other": "#636872",
    "Junk": "#4E535C",
}

JUNK_NAMES = {
    "thumbs.db", "desktop.ini", ".ds_store", "ehthumbs.db", "ehthumbs_vista.db",
    "icon\r", ".localized", "zbthumbnail.info", ".thumbs.db", "picasa.ini",
}
JUNK_EXTS = {
    "tmp", "temp", "crdownload", "part", "partial", "download", "bak~", "dmp", "chk",
    "wbk", "asd", "swp", "swo",
}

# Folders that must never be scanned or touched.
SKIP_DIRS = {
    "$recycle.bin", "system volume information", "recycler", "recycled",
    ".trashes", ".trash", ".spotlight-v100", ".fseventsd", ".temporaryitems",
    ".documentrevisions-v100", "lost+found", "$windows.~bt", "$windows.~ws",
    "found.000", "msocache", ".git", "node_modules", "__pycache__", ".venv", "venv",
}

COPY_PATTERN = re.compile(
    r"(\bcopy\b|\bcopie\b|\bkopie\b|\bcopia\b|- copy|_copy|\(\d+\)|\s\d$|~\d|\bduplicate\b|\bbackup\b)",
    re.IGNORECASE,
)

# Smart document topic rules (multi-language: EN / FR / DE / ES)
_DOC_TOPICS: list[tuple[str, re.Pattern[str]]] = [
    (
        "Finance & Billing",
        re.compile(
            r"\b(invoice|facture|receipt|re[çc]u|tax|imp[oô]t|bank|banque|relev[ée]|"
            r"statement|payslip|bulletin|fiche.?de.?paie|salary|salaire|devis|quote|"
            r"billing|accounting|comptabilit|budget|expense|remboursement|iban|rib|vat|tva)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "Identity & Legal",
        re.compile(
            r"\b(passport|passeport|id.?card|carte.?d.?identit|cni|visa|permis|license|"
            r"licence|contract|contrat|agreement|accord|attestation|certificat|certificate|"
            r"diplom[ae]|lease|bail|insurance|assurance|nda|legal|juridique|notaire|acte)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "Medical & Health",
        re.compile(
            r"\b(medical|m[ée]dical|ordonnance|prescription|lab.?report|bilan|analyse|"
            r"radio|radiographie|irm|mri|scanner|dental|dentaire|dentiste|clinic|clinique|"
            r"hospital|h[ôo]pital|patient|vaccin|health|sant[ée]|mutuelle)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "Work & Career",
        re.compile(
            r"\b(resume|r[ée]sum[ée]|cv|curriculum|cover.?letter|lettre.?de.?motivation|"
            r"portfolio|proposal|proposition|roadmap|minutes|compte.?rendu|brief|pitch|"
            r"onboarding|interview|entretien|report|rapport)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "Scans",
        re.compile(
            r"(\bscan\b|\bscan\s+\d+|camscanner|adobe.?scan|genius.?scan|\bscann?[ée]\w*\b|\bdoc\s+\d{6,}|\bimg\s+\d{6,}.*\.pdf$)",
            re.IGNORECASE,
        ),
    ),
]

# Project & portable app bundle detection signatures
PROJECT_MARKER_FILES = {
    "package.json": ("Code project (Node.js)", "Projects"),
    "pyproject.toml": ("Code project (Python)", "Projects"),
    "setup.py": ("Code project (Python)", "Projects"),
    "requirements.txt": ("Code project (Python)", "Projects"),
    "cargo.toml": ("Code project (Rust)", "Projects"),
    "go.mod": ("Code project (Go)", "Projects"),
    "composer.json": ("Code project (PHP)", "Projects"),
    "pom.xml": ("Code project (Java/Maven)", "Projects"),
    "build.gradle": ("Code project (Gradle)", "Projects"),
    "cmakelists.txt": ("Code project (C/C++)", "Projects"),
    "pubspec.yaml": ("Code project (Flutter/Dart)", "Projects"),
    "gemfile": ("Code project (Ruby)", "Projects"),
    "docker-compose.yml": ("Dev project (Docker)", "Projects"),
    "docker-compose.yaml": ("Dev project (Docker)", "Projects"),
}

PROJECT_MARKER_EXTS = {
    ".sln": ("Code project (.NET)", "Projects"),
    ".csproj": ("Code project (.NET)", "Projects"),
    ".xcodeproj": ("Code project (Xcode)", "Projects"),
    ".prproj": ("Creative project (Premiere Pro)", "Creative Projects"),
    ".aep": ("Creative project (After Effects)", "Creative Projects"),
    ".drp": ("Creative project (DaVinci Resolve)", "Creative Projects"),
    ".als": ("Audio project (Ableton Live)", "Creative Projects"),
    ".flp": ("Audio project (FL Studio)", "Creative Projects"),
    ".lrcat": ("Photo catalog (Lightroom)", "Creative Projects"),
}


def classify(ext: str) -> tuple[str, str]:
    return _MAP.get(ext.lower(), ("Other", "Other"))


def detect_doc_topic(name: str, folder: str = "") -> str | None:
    """Infer a smart semantic topic for a document from its filename and parent folder."""
    haystack = f"{os.path.basename(folder)} {name}".replace("_", " ").replace("-", " ")
    for topic, pattern in _DOC_TOPICS:
        if pattern.search(haystack):
            return topic
    return None


def detect_bundle(dirpath: str, dirnames: list[str], filenames: list[str]) -> tuple[str, str] | None:
    """Detect whether a directory is an atomic project, website, or portable app bundle.

    Returns (kind_label, target_group) or None.
    """
    low_dirs = {d.lower() for d in dirnames}
    low_files = {f.lower() for f in filenames}

    if ".git" in low_dirs:
        return ("Git repository", "Projects")

    for marker, info in PROJECT_MARKER_FILES.items():
        if marker in low_files:
            return info

    for fn in low_files:
        for ext, info in PROJECT_MARKER_EXTS.items():
            if fn.endswith(ext):
                return info

    # Portable Windows application folder (e.g. contains .exe alongside .dlls or runtime/)
    exe_count = sum(1 for f in low_files if f.endswith(".exe"))
    dll_count = sum(1 for f in low_files if f.endswith(".dll"))
    if exe_count >= 1 and (dll_count >= 2 or "runtime" in low_dirs or ("app" in low_dirs and "runtime" in low_dirs)):
        return ("Portable application", "Portable Apps")

    # Static website folder
    if "index.html" in low_files and (
        bool(low_dirs & {"css", "js", "assets", "images", "img", "styles", "scripts"})
        or any(f.endswith((".css", ".js")) for f in low_files)
    ):
        return ("Website bundle", "Projects")

    return None


def is_junk(name: str, ext: str, size: int) -> str | None:
    """Return a reason string when the file is junk, else None."""
    low = name.lower()
    if low in JUNK_NAMES:
        return "System thumbnail/metadata file"
    if low.startswith("._") and size <= 8192:
        return "macOS resource fork"
    if low.startswith("~$"):
        return "Office lock/temp file"
    if ext.lower() in JUNK_EXTS:
        return "Temporary / incomplete download"
    if size == 0:
        return "Empty file (0 bytes)"
    return None
