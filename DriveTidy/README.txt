DriveTidy 2.1 - Smart Drive Analyzer & Organizer (portable, Windows 10/11 64-bit)
=================================================================================

NOTHING TO INSTALL. Everything it needs (Python 3.12, Qt 6, Pillow, HEIC support,
music tags, Visual C++ runtime) is bundled inside this folder.

1. Extract the WHOLE folder (don't run from inside a zip archive).
2. Double-click DriveTidy.exe.
   The first time, Windows SmartScreen may say "Windows protected your PC" because
   the app isn't code-signed: click "More info" > "Run anyway".

You can keep the folder anywhere, even on a USB stick, and run it on any Windows PC.

What's new in DriveTidy 2.1:
  - Precision Storage Instrument Redesign: Obsidian Graphite & Signal Amber dark theme
    and Alabaster Parchment & Burnished Copper light theme, Bahnschrift + Consolas
    tabular telemetry, indexed 01-06 architectural accordions, flat tab-rail navigation,
    unified hairline Metric Ledger, calibrated 270-degree Health Dial, matte mineral
    Storage Treemap, and machined checkboxes.
  - Effortless Quick-Start: clickable Hardware Drive Cards with live capacity gauges +
    full-window Drag-and-Drop (drop any folder or drive straight onto DriveTidy!).
  - Drive Health Score (0-100) with animated ring gauge, 1-click Smart Auto-Tidy banner,
    interactive Visual Storage Treemap & Category Bars, Year Timeline chart, and
    standalone HTML Executive Report & CSV export.
  - Smart File Explorer with sub-millisecond SQLite FTS5 trigram search (Ctrl+F),
    power search operators (ext:pdf, >50mb, year:2024, in:folder, is:blurry, -exclude),
    BM25 relevance ranking, live Ctrl+K file search, smart filter chips & Largest Folders.
  - High-Speed Indexing Engine: zero-extra-syscall parallel os.scandir() traversal,
    slotted low-memory file records, parallel BLAKE2b hashing, and a persistent
    SQLite WAL incremental cache (%LOCALAPPDATA%\DriveTidy\index_cache.db) that skips
    re-reading unchanged metadata and hashes on repeat scans.
  - Enhanced Duplicates & Similar Photos with adjustable live tolerance slider,
    smart keep strategies, sharpness scoring, Side-by-Side view, and an interactive
    Split-Wipe Curtain slider to compare two photos directly on top of each other.
  - Automatic Project & Portable App Protection (keeps Git repos, code/creative
    projects, websites, and portable apps intact so they are never split apart).
  - Visual Smart Organizer Preset Cards (Balanced Clean, Photographer Archive, Document
    Tidy, Minimalist, Clean Only), Before -> After transformation preview, Smart Document
    Topics (Finance, Identity, Medical, Work, Scans), Smart File Renaming, Custom Routing
    Rules, and Destination Folder Tree preview.
  - Quarantine Inspector (_Duplicates & _Junk) with safe Windows Recycle Bin cleanup
    and full one-click Undo history.
  - Bulletproof USB Resilience & Exception Handling:
      * Manual Pause / Resume (Ctrl+P) for scans, duplicate checks, organize & undo.
      * Automatic Pause on Drive Disconnect with automatic Resume once reconnected
        (retries the exact interrupted folder/file & cleans up half-copied partials).
      * Auto-pause on Disk Full, automatic retry for transiently locked files,
        immediate Undo log flushing + local recovery backup in %LOCALAPPDATA%\DriveTidy.
      * Live USB hot-plug detection (auto-refreshes drive cards when plugged in/out).
      * Friendly Diagnostics & Issue Center translating Windows/IO errors into plain-
        English explanations and fixes, backed by a rotating drivetidy.log.

Safety first:
  Nothing is ever permanently deleted by organizing: duplicates go to "_Duplicates"
  and junk to "_Junk". Every applied plan can be undone from Quarantine & History.

If it fails to start, details are written to %LOCALAPPDATA%\DriveTidy\error.log

Folders:  DriveTidy.exe (launcher)   app\ (DriveTidy code)   runtime\ (bundled Python + libraries)
