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
        grade, color = "Excellent", "#439E72"
    elif score >= 70:
        grade, color = "Good", "#5B84A8"
    elif score >= 48:
        grade, color = "Needs Tidy", "#D99126"
    else:
        grade, color = "Cluttered", "#C9524F"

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
<title>DriveTidy Audit Report — {html.escape(res.root)}</title>
<style>
:root {{ --bg:#0B0C0E; --card:#131519; --border:#262A32; --text:#F0F1F3; --muted:#7A828F; --accent:#E59A2B; }}
* {{ box-sizing:border-box; }}
body {{ margin:0; padding:36px; background:var(--bg); color:var(--text); font-family:"Segoe UI",system-ui,sans-serif; }}
.wrap {{ max-width:1080px; margin:0 auto; }}
h1 {{ margin:0 0 6px; font-family:"Bahnschrift","Segoe UI",sans-serif; font-size:26px; letter-spacing:0.2px; }}
h2 {{ margin:28px 0 12px; font-family:"Bahnschrift","Segoe UI",sans-serif; font-size:15px; letter-spacing:0.6px; text-transform:uppercase; color:#B6BCC6; }}
.muted {{ color:var(--muted); font-size:12.5px; }}
.ledger {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(160px,1fr)); background:var(--card); border:1px solid var(--border); border-radius:6px; margin:20px 0; overflow:hidden; }}
.cell {{ padding:16px 18px; border-right:1px solid var(--border); }}
.cell:last-child {{ border-right:none; }}
.kpi {{ font-family:"Bahnschrift","Consolas",sans-serif; font-size:24px; font-weight:600; margin-bottom:4px; }}
.micro {{ font-family:"Consolas",monospace; font-size:10.5px; letter-spacing:0.8px; text-transform:uppercase; color:var(--muted); }}
.recs {{ background:var(--card); border:1px solid var(--border); border-radius:6px; overflow:hidden; }}
.rec {{ padding:13px 16px; border-bottom:1px solid var(--border); border-left:2px solid var(--border); }}
.rec:last-child {{ border-bottom:none; }}
.rec.high {{ border-left-color:#C9524F; }}
.rec.medium {{ border-left-color:var(--accent); }}
.rec.success {{ border-left-color:#439E72; }}
.rec-head {{ display:flex; justify-content:space-between; align-items:center; gap:12px; }}
.rec p {{ margin:5px 0 0; color:var(--muted); font-size:12.5px; }}
.pill {{ font-family:"Consolas",monospace; background:#1B1F26; color:#B6BCC6; border:1px solid var(--border); padding:2px 8px; border-radius:3px; font-size:11px; }}
table {{ width:100%; border-collapse:collapse; background:var(--card); border:1px solid var(--border); border-radius:6px; overflow:hidden; }}
th, td {{ text-align:left; padding:9px 12px; border-bottom:1px solid var(--border); font-size:12.5px; }}
th {{ font-family:"Consolas",monospace; font-size:11px; text-transform:uppercase; letter-spacing:0.5px; color:var(--muted); font-weight:600; background:#111316; }}
.num {{ text-align:right; font-family:"Consolas",monospace; font-variant-numeric:tabular-nums; }}
.dot {{ display:inline-block; width:8px; height:8px; border-radius:2px; margin-right:8px; }}
.bar-bg {{ height:6px; background:#21252D; border-radius:2px; overflow:hidden; }}
.bar {{ height:6px; border-radius:2px; }}
@media print {{ body {{ background:#FAF8F4; color:#17181B; }} .ledger, .recs, table {{ background:#FFF; border-color:#D8D3C6; }} }}
</style>
</head>
<body>
<div class="wrap">
  <h1>DriveTidy Storage Audit</h1>
  <div class="muted">Target: <strong>{html.escape(res.root)}</strong> &middot; Generated {datetime.now():%Y-%m-%d %H:%M}</div>
  <div class="ledger">
    <div class="cell"><div class="kpi" style="color:{health.color}">{health.score}<span style="font-size:14px;color:var(--muted)">/100</span></div><div class="micro">Health · {html.escape(health.grade)}</div></div>
    <div class="cell"><div class="kpi">{len(res.files):,}</div><div class="micro">Total Files</div></div>
    <div class="cell"><div class="kpi">{human_size(res.total_size)}</div><div class="micro">Footprint</div></div>
    <div class="cell"><div class="kpi" style="color:var(--accent)">{human_size(dup_wasted)}</div><div class="micro">Duplicate Waste</div></div>
    <div class="cell"><div class="kpi">{len(res.bundles):,}</div><div class="micro">Protected Bundles</div></div>
    <div class="cell"><div class="kpi">{junk_count:,}</div><div class="micro">Junk Files</div></div>
  </div>
  <h2>Actionable Findings</h2>
  <div class="recs">{rec_rows}</div>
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
