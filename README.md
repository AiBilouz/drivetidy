# DriveTidy

**Standalone Windows Desktop USB & Hard Drive Analyzer and Organizer — Animated Accordion Workspace, Sub-Millisecond SQLite FTS5 Search, Perceptual Split-Wipe Photo Deduplication, Auto-Pause on Drive Disconnect, and One-Click Undo.**

[![Release](https://img.shields.io/github/v/release/AiBilouz/drivetidy?color=3b82f6&style=flat-square)](https://github.com/AiBilouz/drivetidy/releases/latest)
[![Platform](https://img.shields.io/badge/platform-Windows%20x64-0b0c0e?style=flat-square)](https://github.com/AiBilouz/drivetidy/releases/latest)
[![License: MIT](https://img.shields.io/badge/license-MIT-34d399?style=flat-square)](LICENSE)

---

## Download for Windows

Grab the latest standalone builds from **[GitHub Releases](https://github.com/AiBilouz/drivetidy/releases/latest)** — Python 3.12, Qt 6 (PySide6), Pillow, HEIC support, audio tagging, and Visual C++ runtime are all bundled inside:

| Artifact | Best For |
| --- | --- |
| **`DriveTidy-2.0.0-Setup-x64.exe`** | **Recommended** — One-click per-user Windows installer with Desktop & Start Menu shortcuts and instant launch (no UAC admin prompt required). |
| **`DriveTidy-2.0.0-Portable-x64.zip`** | Zero-install portable folder archive — extract anywhere (even onto a USB drive) and double-click `DriveTidy.exe`. |
| **`SHA256SUMS.txt`** | Cryptographic SHA-256 verification checksums for release binaries. |

---

## Interface Preview

### Overview, Drive Health Score & Interactive Storage Treemap (Dark Midnight)
![DriveTidy Overview & Storage Treemap](docs/screenshots/overview-treemap-dark.png)

### Perceptual Photo Deduplication & Split-Wipe Curtain Comparison
![DriveTidy Duplicates & Split-Wipe Compare](docs/screenshots/duplicates-splitwipe-dark.png)

### Sub-Millisecond SQLite FTS5 Smart File Explorer & Power Search
![DriveTidy SQLite FTS5 File Explorer](docs/screenshots/explorer-fts5-dark.png)

### Visual Smart Organizer Presets, Before → After Banner & Folder Tree Preview
![DriveTidy Smart Organizer & Folder Tree](docs/screenshots/organize-presets-dark.png)

### Spotlight Command Palette (`Ctrl+K`) & Crisp Porcelain Light Theme
| Spotlight Command Palette (`Ctrl+K`) | Crisp Porcelain (Light Mode) |
| --- | --- |
| ![Command Palette](docs/screenshots/command-palette-dark.png) | ![Light Theme](docs/screenshots/overview-light.png) |

### Bulletproof USB Disconnect Auto-Pause & Diagnostics Recovery
![DriveTidy USB Disconnect Auto-Pause Banner](docs/screenshots/disconnect-recovery-dark.png)

---

## Key Features

- **Polished Animated Accordion Workspace & Visual Quick-Start**
  - Clean 6-section collapsible accordion workflow (*Overview & Health*, *Smart File Explorer*, *Duplicates & Similar Photos*, *Protected Bundles*, *Smart Organizer*, *Quarantine & Undo*) with smooth expand/collapse animations, quick-jump stepper bar, optional single-open **Focus Mode**, Dark Midnight / Crisp Porcelain Light themes (`Ctrl+T`), floating toast feedback, clickable **Visual Drive Cards** with live capacity gauges, and full-window **Drag-and-Drop**.
- **High-Speed Indexing & Sub-Millisecond SQLite FTS5 Search (`Ctrl+F` / `Ctrl+K`)**
  - Zero-extra-syscall 4-worker parallel `os.scandir()` traversal paired with slotted low-memory `FileRecord` structures and parallel staged BLAKE2b hashing (`size → head/mid/tail partial → C-speed file_digest`).
  - Persistent SQLite WAL incremental metadata & hash cache (`%LOCALAPPDATA%\DriveTidy\index_cache.db`) keyed by `(size, mtime_ns)` so repeat scans skip unchanged files and hashes automatically.
  - In-memory **SQLite FTS5 trigram index** with BM25 relevance ranking, composite B-Tree indexes, and instant live file search right inside both the Explorer and the floating **`Ctrl+K` Command Palette**.
- **Drive Health Score, Interactive Treemap & Executive Reports**
  - Animated 0–100 **Drive Health Score** ring gauge, 1-click **Smart Auto-Tidy** action banner, squarified interactive **Storage Treemap** (click any tile to drill into its files), Category Bars, Year Timeline chart, and standalone **HTML Executive Report** & **CSV** exports.
- **Perceptual Photo Matcher, Blur Detection & Split-Wipe Comparison**
  - Finds exact BLAKE2b copies and visually similar / resized / burst photos via 64-bit dHash + BK-tree anti-chaining medoid clustering with an instant live **Similarity Tolerance Slider** (no rescan required).
  - Calibrated Laplacian sharpness scoring flags blurry shots automatically, paired with 5 keep strategies (*Smart Best*, *Sharpest*, *Newest*, *Oldest*, *Shortest*) and both **Side-by-Side** and draggable **Split-Wipe Curtain** visual comparison.
- **Project & Portable App Protection + Smart Organizer**
  - Automatically detects Git repositories, Node/Python/Rust/Unity/creative projects, websites, and portable Windows apps so multi-file bundles are never torn apart (keep in place or move intact).
  - 5 visual one-click **Organizer Presets** (*Balanced Clean*, *Photographer Archive*, *Document Tidy*, *Minimalist*, *Clean Only*), multi-language **Smart Document Topics** (*Finance & Billing*, *Identity & Legal*, *Medical & Health*, *Work & Career*, *Scans*), smart file renaming, custom routing rules, **Before → After** summary banner, and live **Destination Folder Tree** preview.
- **Bulletproof USB Resilience, Safety-First Quarantine & One-Click Undo**
  - **Manual Pause / Resume (`Ctrl+P`)** plus **Auto-Pause on Drive Disconnect** and **Auto-Resume on Reconnect** (with automatic retry of the exact interrupted folder/file, Windows USB hot-plug detection, disk-full pause, transient file-lock retries, and crash-safe `.drivetidy_part` atomic copy cleanup).
  - **Diagnostics & Issue Center** translates Windows/POSIX I/O errors into plain-English explanations and fixes backed by a rotating `%LOCALAPPDATA%\DriveTidy\drivetidy.log`.
  - **Never deletes permanently**: duplicates move to `_Duplicates`, junk to `_Junk` (with safe Windows Recycle Bin cleanup), and every run writes an immediately flushed Undo log (mirrored to `%LOCALAPPDATA%\DriveTidy\recovery_logs\`) for full one-click rollback.

---

## Power Search Operators (`Ctrl+F` & `Ctrl+K`)

| Operator | Example | Matches |
| --- | --- | --- |
| Plain keywords | `invoice 2024` | Sub-millisecond FTS5 trigram match ranked by BM25 |
| Extension filter | `ext:pdf` or `.jpg` | Exact file extension (B-Tree indexed) |
| Size bounds | `>50mb`, `<10kb` | Files larger or smaller than threshold (`kb`, `mb`, `gb`) |
| Year filter | `year:2024` | Photos/documents by EXIF, PDF, filename, or modified year |
| Column filters | `in:italy`, `camera:iphone`, `topic:finance` | Scoped folder, camera model, or smart document topic |
| Status flags | `is:dup`, `is:blurry`, `is:gps`, `is:junk`, `is:stale`, `is:excluded` | Bitmask-indexed instant status predicates |
| Negation | `2024 -backup` | Exclude any matching keyword or folder |

---

## Architecture

```text
DriveTidy/
├── app/
│   ├── main.py                      # Hardened entry point, DPI scaling & global exception hooks
│   ├── icon.ico                     # Application icon
│   └── drivetidy/
│       ├── engine.py                # Top-level analysis orchestrator (scan -> dups -> health -> FTS5)
│       ├── scanner.py               # Parallel os.scandir() walker, slotted records & bundle detector
│       ├── index.py                 # Persistent SQLite WAL MetadataCache & in-memory FTS5 SearchIndex
│       ├── duplicates.py            # Staged parallel BLAKE2b exact + dHash BK-tree medoid similar matcher
│       ├── metadata.py              # EXIF/GPS, Laplacian blur score, MP4/MOV, audio tags & PDF reader
│       ├── categories.py            # File taxonomy, smart document topic rules & bundle heuristics
│       ├── insights.py              # Drive Health Score (0-100), recommendations & HTML report exporter
│       ├── organizer.py             # Presets, custom rules, tree preview, crash-safe apply, quarantine & undo
│       ├── resilience.py            # JobControl pause/resume, USB disconnect watchdog & error classifier
│       ├── settings.py              # Persistent theme, rules, exclusions & preferences
│       └── gui/
│           ├── app.py               # Main accordion window, shortcuts, hot-plug watcher & Ctrl+K palette
│           ├── widgets.py           # AccordionStack, DriveTiles, HealthRing, Treemap, Split-Wipe, Banners
│           ├── models.py            # High-performance Qt table models for Explorer & Plan preview
│           ├── support.py           # Async ThumbnailManager, Worker thread bridge & Windows drive API
│           ├── icons.py             # Crisp vector QPainter icon badges
│           └── theme.py             # Dark Midnight & Crisp Porcelain Light QSS design tokens
└── README.txt                       # Portable distribution quick-start guide
scripts/
├── drivetidy.iss                    # Inno Setup per-user Windows x64 installer definition
└── package_release.ps1              # Automated Setup .exe, Portable .zip & SHA256SUMS.txt builder
tests/
└── test_drivetidy.py                # Automated engine, FTS5, incremental cache & USB resilience test suite
```

---

## Running & Packaging from Source (Windows)

**Prerequisites:** Python 3.12+ (or use the bundled portable runtime from a release archive). Packaging additionally uses [Inno Setup](https://jrsoftware.org/isinfo.php) (`iscc`) and [7-Zip](https://www.7-zip.org/) (`7z`).

```powershell
# Install Python dependencies
pip install -r requirements.txt

# Launch DriveTidy from source
python DriveTidy\app\main.py

# Run automated engine, SQLite FTS5, incremental cache & USB disconnect recovery tests
python -u tests\test_drivetidy.py

# Package standalone Windows Setup installer, Portable ZIP & SHA256SUMS.txt into release/
powershell -ExecutionPolicy Bypass -File scripts\package_release.ps1
```

---

## License

Released under the [MIT License](LICENSE).
