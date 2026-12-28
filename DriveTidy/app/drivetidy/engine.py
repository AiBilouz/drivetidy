"""Full analysis pipeline used by the GUI and the command line:
Parallel zero-syscall scan -> Incremental SQLite cache -> Parallel BLAKE2b & dHash
-> Sub-millisecond SQLite FTS5 SearchIndex -> Drive Health Report.
"""
from __future__ import annotations

import time

from . import duplicates, index, insights, organizer, scanner
from .resilience import JobControl, ensure_control


def analyze(
    root: str,
    dest_root: str,
    similar: bool = True,
    threshold: int = 6,
    detect_bundles: bool = True,
    use_cache: bool = True,
    exclude_names: set[str] | None = None,
    progress=None,
    cancel=None,
    control: JobControl | None = None,
) -> scanner.ScanResult:
    t0 = time.monotonic()
    prog = progress or (lambda *a: None)
    ctrl = control or ensure_control(cancel)
    ctrl.add_watch(root, must_exist=True)

    res = scanner.scan(
        root,
        progress=progress,
        cancel=ctrl,
        control=ctrl,
        exclude=organizer.special_dirs(dest_root),
        exclude_names=exclude_names,
        similar_images=similar,
        detect_bundles=detect_bundles,
        use_cache=use_cache,
    )
    res.exact_groups = duplicates.find_exact(res.files, progress=progress, cancel=ctrl, control=ctrl)
    if similar:
        res.similar_groups = duplicates.find_similar(
            res.files, res.exact_groups, threshold, progress=progress, cancel=ctrl, control=ctrl
        )

    # Persist metadata & computed file hashes to SQLite WAL cache for instant future scans
    if use_cache and res.files:
        prog("Updating incremental index cache", len(res.files), len(res.files), "Saving fingerprints")
        index.MetadataCache().save_root(root, res.files)

    # Build in-memory SQLite FTS5 trigram + composite B-Tree index for sub-millisecond search
    dup_paths: set[str] = set()
    for g in res.exact_groups + res.similar_groups:
        for f in g.files:
            dup_paths.add(f.path)
    prog("Building FTS5 search index", len(res.files), len(res.files), "Trigram + B-Tree")
    res.search_index = index.SearchIndex(res.files, dup_paths=dup_paths)
    res.index_ms = res.search_index.build_ms

    res.scan_seconds = round(time.monotonic() - t0, 2)
    res.error_entries = list(ctrl.errors)
    res.health = insights.build_health_report(res)
    return res
