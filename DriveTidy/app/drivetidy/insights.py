"""Drive Health Score engine, actionable smart recommendations, timeline analytics,
and standalone HTML executive report exporter."""
from __future__ import annotations

import html
import time
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import datetime

from .categories import CATEGORY_COLORS
from .scanner import ScanResult, human_size

LARGE_THRESHOLD = 50 * 1024 * 1024          # 50 MB
STALE_SECONDS = 2 * 365 * 24 * 3600         # 2 years


@dataclass
class Recommendation:
    id: str
    severity: str       # high | medium | info | success
    title: str
    detail: str
    metric: str
    action_label: str
    target_section: str  # duplicates | explorer | bundles | organize
    filter_payload: dict = field(default_factory=dict)


@dataclass
class HealthReport:
    score: int
    grade: str
    color: str
    subscores: dict[str, int]
    recommendations: list[Recommendation]
    timeline: list[tuple[int, int, int]]   # [(year, count, size)]
    large_count: int = 0
    large_size: int = 0
    stale_count: int = 0
    stale_size: int = 0
    blurry_count: int = 0
    gps_count: int = 0
    doc_topics: dict[str, int] = field(default_factory=dict)
    cameras: list[tuple[str, int]] = field(default_factory=list)


def build_health_report(res: ScanResult) -> HealthReport:
    total_files = len(res.files)
    total_size = max(1, res.total_size)
    now_ts = time.time()

    # Exact duplicate waste
    dup_wasted = sum(g.potential for g in res.exact_groups)
    dup_file_count = sum(len(g.files) - 1 for g in res.exact_groups)
    dup_ratio = dup_wasted / total_size

    # Junk & empty dirs
    junk_files = [f for f in res.files if f.junk_reason]
    junk_size = sum(f.size for f in junk_files)
    junk_ratio = len(junk_files) / max(1, total_files)

    # Root-level clutter & deep nesting
    root_files = [f for f in res.files if not f.folder and not f.junk_reason]
    deep_files = [f for f in res.files if f.rel.count("\\") + f.rel.count("/") >= 6]
    root_ratio = len(root_files) / max(1, total_files)
    deep_ratio = len(deep_files) / max(1, total_files)

    # Media metadata completeness & blurriness
    photos = [f for f in res.files if f.category == "Photos" and not f.junk_reason]
    dated_photos = [f for f in photos if f.date_taken is not None]
    blurry_photos = [f for f in photos if f.is_blurry]
    gps_count = sum(1 for f in photos if f.has_gps)
    cameras = Counter(f.camera for f in photos if f.camera).most_common(6)

    # Large & stale files
    large_files = [f for f in res.files if f.size >= LARGE_THRESHOLD and not f.junk_reason]
    stale_files = [f for f in res.files if (now_ts - f.mtime) >= STALE_SECONDS and not f.junk_reason]

    # Document smart topics
    doc_topics = dict(Counter(f.doc_topic for f in res.files if f.doc_topic).most_common())

    # Timeline (year -> count, size)
    yr_count: dict[int, int] = defaultdict(int)
    yr_size: dict[int, int] = defaultdict(int)
    for f in res.files:
        if f.junk_reason:
            continue
        y = f.best_date.year
        if 1985 <= y <= datetime.now().year + 1:
            yr_count[y] += 1
            yr_size[y] += f.size
    timeline = [(y, yr_count[y], yr_size[y]) for y in sorted(yr_count)]

    # Compute transparent sub-scores (0..100)
    s_dups = max(0, min(100, round(100 - (dup_ratio * 240) - min(25, len(res.exact_groups) * 0.4))))
    s_junk = max(0, min(100, round(100 - (junk_ratio * 300) - min(25, len(res.empty_dirs) * 0.8))))
    s_struct = max(0, min(100, round(100 - (root_ratio * 65) - (deep_ratio * 55) - (15 if len(root_files) > 30 else 0))))
    if photos:
        meta_cov = len(dated_photos) / len(photos)
        blur_pen = (len(blurry_photos) / len(photos)) * 40
        s_media = max(0, min(100, round(55 + meta_cov * 45 - blur_pen)))
    else:
        s_media = 100

    score = round(s_dups * 0.35 + s_junk * 0.25 + s_struct * 0.25 + s_media * 0.15)
    if total_files == 0:
        score = 100

    if score >= 88:
        grade, color = "Excellent", "#22C55E"
    elif score >= 70:
        grade, color = "Good", "#38BDF8"
    elif score >= 48:
        grade, color = "Needs Tidy", "#F59E0B"
    else:
        grade, color = "Cluttered", "#EF4444"

    # Build prioritized smart recommendations
    recs: list[Recommendation] = []
    if dup_file_count > 0:
        recs.append(Recommendation(
            id="exact_dups",
            severity="high" if dup_wasted >= 50 * 1024 * 1024 or dup_file_count >= 10 else "medium",
            title=f"Reclaim {human_size(dup_wasted)} from exact duplicates",
            detail=f"{dup_file_count:,} byte-identical duplicate files found across {len(res.exact_groups):,} groups. Best copies are pre-selected.",
            metric=f"{dup_file_count:,} copies",
            action_label="Review duplicates",
            target_section="duplicates",
            filter_payload={"kind": "exact"},
        ))

    if res.similar_groups:
        sim_pot = sum(g.potential for g in res.similar_groups)
        recs.append(Recommendation(
            id="similar_photos",
            severity="medium",
            title=f"Compare {len(res.similar_groups):,} similar / burst photo groups",
            detail=f"Up to {human_size(sim_pot)} in resized, re-exported, or burst shots detected via perceptual hashing.",
            metric=f"{len(res.similar_groups):,} groups",
            action_label="Compare side-by-side",
            target_section="duplicates",
            filter_payload={"kind": "similar"},
        ))

    if junk_files or res.empty_dirs:
        parts = []
        if junk_files:
            parts.append(f"{len(junk_files):,} junk/temp files ({human_size(junk_size)})")
        if res.empty_dirs:
            parts.append(f"{len(res.empty_dirs):,} empty folders")
        recs.append(Recommendation(
            id="junk_cleanup",
            severity="medium" if len(junk_files) >= 15 else "info",
            title="Quarantine clutter & empty folders",
            detail="Found " + " and ".join(parts) + ". Safe to isolate into _Junk with one-click Undo.",
            metric=f"{len(junk_files) + len(res.empty_dirs):,} items",
            action_label="Inspect junk",
            target_section="explorer",
            filter_payload={"chip": "junk"},
        ))

    if res.bundles:
        b_size = sum(b.total_size for b in res.bundles)
        recs.append(Recommendation(
            id="protected_bundles",
            severity="info",
            title=f"{len(res.bundles):,} project / app bundle{'s' if len(res.bundles) != 1 else ''} auto-protected",
            detail=f"Keeping {human_size(b_size)} of code projects, websites, or portable apps intact so their internal paths never break.",
            metric=f"{len(res.bundles):,} protected",
            action_label="Configure bundles",
            target_section="bundles",
            filter_payload={},
        ))

    if blurry_photos:
        recs.append(Recommendation(
            id="blurry_photos",
            severity="info",
            title=f"Review {len(blurry_photos):,} low-sharpness / blurry photos",
            detail="Laplacian edge analysis flagged potentially out-of-focus or shaky camera shots.",
            metric=f"{len(blurry_photos):,} blurry",
            action_label="View blurry photos",
            target_section="explorer",
            filter_payload={"chip": "blurry"},
        ))

    if large_files:
        recs.append(Recommendation(
            id="large_files",
            severity="info",
            title=f"Inspect {len(large_files):,} large files (> 50 MB)",
            detail=f"Top space hogs consume {human_size(sum(f.size for f in large_files))} ({sum(f.size for f in large_files) * 100 / total_size:.0f}% of analyzed data).",
            metric=human_size(sum(f.size for f in large_files)),
            action_label="Explore large files",
            target_section="explorer",
            filter_payload={"chip": "large"},
        ))

    if len(root_files) >= 15:
        recs.append(Recommendation(
            id="root_sprawl",
            severity="medium",
            title=f"{len(root_files):,} loose files sitting at drive root",
            detail="Preview a clean categorized folder layout with smart date & document topic sorting.",
            metric=f"{len(root_files):,} loose",
            action_label="Preview organize plan",
            target_section="organize",
            filter_payload={"preset": "balanced"},
        ))

    if not recs:
        recs.append(Recommendation(
            id="clean_drive",
            severity="success",
            title="Your drive looks super clean!",
            detail="No major duplicates, junk clutter, or structural problems were detected.",
            metric=f"{score}/100",
            action_label="Browse files",
            target_section="explorer",
            filter_payload={},
        ))

    return HealthReport(
        score=score,
        grade=grade,
        color=color,
        subscores={
            "Duplicates": s_dups,
            "Junk & Clutter": s_junk,
            "Structure": s_struct,
            "Media Quality": s_media,
        },
        recommendations=recs,
        timeline=timeline,
        large_count=len(large_files),
        large_size=sum(f.size for f in large_files),
        stale_count=len(stale_files),
        stale_size=sum(f.size for f in stale_files),
        blurry_count=len(blurry_photos),
        gps_count=gps_count,
        doc_topics=doc_topics,
        cameras=cameras,
    )


def export_html_report(res: ScanResult, path: str) -> None:
    """Export a clean, standalone, printable HTML executive summary report."""
    health: HealthReport = res.health or build_health_report(res)
    cats = res.by_category()
    max_cat = max((v[1] for v in cats.values()), default=1)
    top_folders = res.folder_stats(limit=15)
    big_files = sorted(res.files, key=lambda f: f.size, reverse=True)[:30]
    dup_wasted = sum(g.potential for g in res.exact_groups)
    junk_count = sum(1 for f in res.files if f.junk_reason)

    cat_rows = []
    for cname, (cnt, sz) in cats.items():
        pct = max(2, int(round(sz * 100 / max(1, max_cat))))
        col = CATEGORY_COLORS.get(cname, "#64748b")
        cat_rows.append(
            f"<tr><td><span class='dot' style='background:{col}'></span>{html.escape(cname)}</td>"
            f"<td style='width:42%'><div class='bar-bg'><div class='bar' style='width:{pct}%;background:{col}'></div></div></td>"
            f"<td class='num'>{human_size(sz)}</td><td class='num'>{cnt:,}</td></tr>"
        )

    rec_rows = "".join(
        f"<div class='rec {r.severity}'><div class='rec-head'><strong>{html.escape(r.title)}</strong>"
        f"<span class='pill'>{html.escape(r.metric)}</span></div><p>{html.escape(r.detail)}</p></div>"
        for r in health.recommendations
    )

    folder_rows = "".join(
        f"<tr><td>{html.escape(fs.rel)}</td><td>{html.escape(fs.top_category)}</td>"
        f"<td class='num'>{fs.file_count:,}</td><td class='num'>{human_size(fs.total_size)}</td></tr>"
        for fs in top_folders
    )

    big_rows = "".join(
        f"<tr><td>{html.escape(f.name)}</td><td>{html.escape(f.folder or '(root)')}</td>"
        f"<td>{html.escape(f.category)} &rsaquo; {html.escape(f.doc_topic or f.subcategory)}</td>"
        f"<td class='num'>{human_size(f.size)}</td></tr>"
        for f in big_files
    )

    doc = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>DriveTidy Report — {html.escape(res.root)}</title>
<style>
:root {{ --bg:#0b0e14; --card:#131823; --border:#232b3b; --text:#f1f5f9; --muted:#94a3b8; }}
* {{ box-sizing:border-box; }}
body {{ margin:0; padding:32px; background:var(--bg); color:var(--text); font-family:"Segoe UI",system-ui,sans-serif; }}
.wrap {{ max-width:1100px; margin:0 auto; }}
h1 {{ margin:0 0 6px; font-size:26px; }}
h2 {{ margin:26px 0 12px; font-size:17px; color:#e2e8f0; }}
.muted {{ color:var(--muted); font-size:13px; }}
.grid {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(175px,1fr)); gap:14px; margin:20px 0; }}
.card {{ background:var(--card); border:1px solid var(--border); border-radius:12px; padding:16px 18px; }}
.kpi {{ font-size:24px; font-weight:700; margin-bottom:4px; }}
.rec {{ background:var(--card); border:1px solid var(--border); border-left:4px solid #38bdf8; border-radius:10px; padding:12px 16px; margin-bottom:10px; }}
.rec.high {{ border-left-color:#ef4444; }}
.rec.medium {{ border-left-color:#f59e0b; }}
.rec.success {{ border-left-color:#22c55e; }}
.rec-head {{ display:flex; justify-content:space-between; align-items:center; gap:12px; }}
.rec p {{ margin:6px 0 0; color:var(--muted); font-size:13px; }}
.pill {{ background:#1e293b; color:#cbd5e1; padding:3px 10px; border-radius:999px; font-size:12px; }}
table {{ width:100%; border-collapse:collapse; background:var(--card); border:1px solid var(--border); border-radius:12px; overflow:hidden; }}
th, td {{ text-align:left; padding:10px 12px; border-bottom:1px solid var(--border); font-size:13px; }}
th {{ color:var(--muted); font-weight:600; background:#10151f; }}
.num {{ text-align:right; font-variant-numeric:tabular-nums; }}
.dot {{ display:inline-block; width:10px; height:10px; border-radius:50%; margin-right:8px; }}
.bar-bg {{ height:10px; background:#1e2433; border-radius:999px; overflow:hidden; }}
.bar {{ height:10px; border-radius:999px; }}
@media print {{ body {{ background:#fff; color:#111; }} .card, .rec, table {{ background:#fff; border-color:#ddd; }} }}
</style>
</head>
<body>
<div class="wrap">
  <h1>DriveTidy Executive Drive Report</h1>
  <div class="muted">Target: <strong>{html.escape(res.root)}</strong> &middot; Generated {datetime.now():%Y-%m-%d %H:%M}</div>
  <div class="grid">
    <div class="card"><div class="kpi" style="color:{health.color}">{health.score} / 100</div><div class="muted">Health Score ({html.escape(health.grade)})</div></div>
    <div class="card"><div class="kpi">{len(res.files):,}</div><div class="muted">Total Files</div></div>
    <div class="card"><div class="kpi">{human_size(res.total_size)}</div><div class="muted">Total Size</div></div>
    <div class="card"><div class="kpi" style="color:#f59e0b">{human_size(dup_wasted)}</div><div class="muted">Exact Duplicate Waste</div></div>
    <div class="card"><div class="kpi" style="color:#38bdf8">{len(res.bundles):,}</div><div class="muted">Protected Bundles</div></div>
    <div class="card"><div class="kpi">{junk_count:,}</div><div class="muted">Junk Files</div></div>
  </div>
  <h2>Smart Recommendations</h2>
  {rec_rows}
  <h2>Storage by Category</h2>
  <table><thead><tr><th>Category</th><th>Share</th><th class="num">Size</th><th class="num">Files</th></tr></thead>
  <tbody>{''.join(cat_rows)}</tbody></table>
  <h2>Largest Folders</h2>
  <table><thead><tr><th>Folder</th><th>Dominant Category</th><th class="num">Files</th><th class="num">Size</th></tr></thead>
  <tbody>{folder_rows}</tbody></table>
  <h2>Top 30 Largest Files</h2>
  <table><thead><tr><th>File</th><th>Folder</th><th>Type</th><th class="num">Size</th></tr></thead>
  <tbody>{big_rows}</tbody></table>
</div>
</body>
</html>"""
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(doc)
