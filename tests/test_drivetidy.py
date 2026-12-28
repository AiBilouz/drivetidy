"""Automated test suite for DriveTidy 2.0.

Covers:
  - Parallel scanner, bundle protection (projects & portable apps), smart document topics
  - Exact SHA-256 duplicates, perceptual similar-photo clustering & Laplacian blur detection
  - Keep strategies, in-place organization, custom routing rules, apply + quarantine + lossless undo
  - HTML Executive Report & CSV export
  - SQLite FTS5 trigram SearchIndex, power search operators & persistent incremental MetadataCache
  - Exception classification, manual pause/cancel, USB disconnect auto-pause/auto-resume & safe log flush
"""
from __future__ import annotations

import errno
import os
import shutil
import sys
import tempfile
import threading
import time
import unittest
from datetime import datetime
from pathlib import Path

APP_DIR = str(Path(__file__).resolve().parent.parent / "DriveTidy" / "app")
if APP_DIR not in sys.path:
    sys.path.insert(0, APP_DIR)

from PIL import Image, ImageDraw, ImageFilter

from drivetidy import duplicates, engine, insights, organizer, scanner
from drivetidy.index import MetadataCache, SearchIndex
from drivetidy.resilience import Cancelled, JobControl, classify_error


def _make_sharp_photo(path: str, size: tuple[int, int] = (800, 600), seed: int = 0) -> None:
    im = Image.new("RGB", size, (35 + seed * 12, 85, 165))
    draw = ImageDraw.Draw(im)
    w, h = size
    draw.rectangle([0, int(h * 0.58), w, h], fill=(38, 92, 52))
    draw.polygon(
        [(0, int(h * 0.58)), (int(w * 0.3), int(h * 0.22)), (int(w * 0.62), int(h * 0.58))],
        fill=(65, 72, 92),
    )
    draw.polygon(
        [(int(w * 0.42), int(h * 0.58)), (int(w * 0.75), int(h * 0.16)), (w, int(h * 0.58))],
        fill=(88, 96, 118),
    )
    draw.ellipse([int(w * 0.12), int(h * 0.1), int(w * 0.26), int(h * 0.28)], fill=(250, 215, 95))
    for x in range(40, w - 40, 24):
        draw.line([(x, int(h * 0.62)), (x, int(h * 0.92))], fill=(180, 230, 140), width=2)
    for y in range(int(h * 0.62), int(h * 0.92), 18):
        draw.line([(40, y), (w - 40, y)], fill=(20, 50, 28), width=2)
    im.save(path, "JPEG", quality=92)


def _make_blurry_copy(src: str, dst: str) -> None:
    with Image.open(src) as im:
        blur = im.resize((640, 480)).filter(ImageFilter.GaussianBlur(radius=6))
        blur.save(dst, "JPEG", quality=72)


def _make_pdf(path: str, title: str, year: int = 2024) -> None:
    content = (
        f"%PDF-1.4\n1 0 obj\n<< /Title ({title}) /Author (DriveTidy Test) "
        f"/CreationDate (D:{year}0514120000Z) /Count 4 >>\nendobj\n%%EOF\n"
    ).encode("latin-1")
    with open(path, "wb") as fh:
        fh.write(content)


def _build_mock_drive(root: str) -> None:
    os.makedirs(os.path.join(root, "DCIM", "Trip"), exist_ok=True)
    os.makedirs(os.path.join(root, "Backup_Old"), exist_ok=True)
    p1 = os.path.join(root, "DCIM", "Trip", "IMG_20240512_1001.jpg")
    _make_sharp_photo(p1, (900, 650), seed=1)
    shutil.copy2(p1, os.path.join(root, "Backup_Old", "IMG_20240512_1001 (1).jpg"))
    _make_blurry_copy(p1, os.path.join(root, "DCIM", "Trip", "IMG_20240512_1001_blur.jpg"))

    p2 = os.path.join(root, "DCIM", "Trip", "IMG-20230820-WA0014.jpg")
    _make_sharp_photo(p2, (720, 540), seed=5)

    sc = os.path.join(root, "Screenshot 2024-09-02.png")
    Image.new("RGB", (1920, 1080), (20, 30, 48)).save(sc, "PNG")

    os.makedirs(os.path.join(root, "Cabinet"), exist_ok=True)
    inv = os.path.join(root, "Cabinet", "Invoice_2024_ACME.pdf")
    _make_pdf(inv, "ACME Invoice May 2024", 2024)
    shutil.copy2(inv, os.path.join(root, "Backup_Old", "Invoice_2024_ACME - Copy.pdf"))
    _make_pdf(os.path.join(root, "Cabinet", "Passport_2023.pdf"), "Passport Copy", 2023)
    _make_pdf(os.path.join(root, "Cabinet", "SCAN_20240812.pdf"), "Scanned Doc", 2024)
    with open(os.path.join(root, "Medical_Lab_Report.docx"), "wb") as fh:
        fh.write(b"PK\x03\x04medical report test payload" * 100)
    with open(os.path.join(root, "CV_Jane_Doe_2025.docx"), "wb") as fh:
        fh.write(b"PK\x03\x04resume test payload" * 100)

    with open(os.path.join(root, "DJI_0042_20240615.mp4"), "wb") as fh:
        fh.write(b"\x00\x00\x00\x18ftypmp42" + b"v" * 80000)
    with open(os.path.join(root, "Archive_2022.zip"), "wb") as fh:
        fh.write(b"PK\x03\x04" + b"z" * 40000)

    with open(os.path.join(root, "Thumbs.db"), "wb") as fh:
        fh.write(b"thumbdata" * 50)
    with open(os.path.join(root, "._hidden_mac"), "wb") as fh:
        fh.write(b"macfork" * 10)
    with open(os.path.join(root, "empty_notes.txt"), "wb") as fh:
        pass
    with open(os.path.join(root, "unfinished.crdownload"), "wb") as fh:
        fh.write(b"partial" * 20)
    os.makedirs(os.path.join(root, "EmptyFolder_Unused"), exist_ok=True)

    proj = os.path.join(root, "MyWebApp")
    os.makedirs(os.path.join(proj, "assets"), exist_ok=True)
    with open(os.path.join(proj, "package.json"), "w", encoding="utf-8") as fh:
        fh.write('{"name": "my-web-app", "version": "1.0.0"}')
    with open(os.path.join(proj, "index.js"), "w", encoding="utf-8") as fh:
        fh.write("console.log('hello');\n")
    Image.new("RGB", (256, 256), (40, 120, 220)).save(os.path.join(proj, "assets", "logo.png"))

    appb = os.path.join(root, "MiniToolPortable")
    os.makedirs(appb, exist_ok=True)
    for fn in ("MiniTool.exe", "core.dll", "ui.dll", "readme.txt"):
        with open(os.path.join(appb, fn), "wb") as fh:
            fh.write(b"MZ" + fn.encode() * 40)


def _cleanup_cache_root(root: str) -> None:
    try:
        cache = MetadataCache()
        with cache._connect() as con:
            con.execute("DELETE FROM file_cache WHERE root_key = ?", (os.path.normcase(os.path.abspath(root)),))
            con.commit()
    except Exception:
        pass


class TestDriveTidyEngine(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.mkdtemp(prefix="drivetidy_test_engine_")

    def tearDown(self) -> None:
        _cleanup_cache_root(self.tmp)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_analyze_bundles_duplicates_topics_apply_and_undo(self) -> None:
        _build_mock_drive(self.tmp)
        dest = os.path.join(self.tmp, "Organized")
        res = engine.analyze(self.tmp, dest, similar=True, threshold=8, detect_bundles=True, use_cache=False)

        bundle_names = {b.name for b in res.bundles}
        self.assertIn("MyWebApp", bundle_names)
        self.assertIn("MiniToolPortable", bundle_names)

        self.assertEqual(len(res.exact_groups), 2)
        for g in res.exact_groups:
            self.assertNotIn("Backup_Old", g.keep.rel)

        self.assertGreaterEqual(len(res.similar_groups), 1)
        self.assertNotIn("blur", res.similar_groups[0].keep.name.lower())
        blur_recs = [f for f in res.files if "blur" in f.name]
        self.assertTrue(blur_recs and blur_recs[0].is_blurry)

        topics = {f.name: f.doc_topic for f in res.files if f.doc_topic}
        self.assertEqual(topics.get("Invoice_2024_ACME.pdf"), "Finance & Billing")
        self.assertEqual(topics.get("Passport_2023.pdf"), "Identity & Legal")
        self.assertEqual(topics.get("Medical_Lab_Report.docx"), "Medical & Health")
        self.assertEqual(topics.get("CV_Jane_Doe_2025.docx"), "Work & Career")
        self.assertEqual(topics.get("SCAN_20240812.pdf"), "Scans")

        for strat_key, _ in duplicates.KEEP_STRATEGIES:
            duplicates.apply_keep_strategy(res.exact_groups, strategy=strat_key, select_others=True)
            for g in res.exact_groups:
                self.assertNotIn(g.keep.path, g.remove)
                self.assertEqual(len(g.remove), len(g.files) - 1)
        duplicates.apply_keep_strategy(res.exact_groups, strategy="smart", select_others=True)

        dup_remove = {p for g in res.exact_groups for p in g.remove}
        plan_inplace = organizer.build_plan(res, organizer.Options(dest_root=self.tmp, mode="move"), dup_remove)
        self.assertGreater(len(plan_inplace), 5)
        for it in plan_inplace:
            self.assertNotIn("MyWebApp", it.src)
            self.assertNotIn("MiniToolPortable", it.src)

        proj_bundle = next(b for b in res.bundles if b.name == "MyWebApp")
        opt = organizer.Options(
            dest_root=dest,
            mode="move",
            doc_by_topic=True,
            rename_mode="clean_name",
            custom_rules=[organizer.CustomRule("Drone Videos", "contains", "DJI_", "DroneFootage", True)],
            bundle_actions={os.path.normcase(os.path.abspath(proj_bundle.path)): "move_intact"},
        )
        plan = organizer.build_plan(res, opt, dup_remove)
        self.assertTrue(any("DroneFootage" in it.dst for it in plan))
        self.assertTrue(any(it.is_bundle and it.kind == "bundle" and "MyWebApp" in it.dst for it in plan))
        self.assertTrue(any("Finance & Billing" in it.dst for it in plan))
        self.assertTrue(any(it.kind == "duplicate" for it in plan))
        self.assertTrue(any(it.kind == "junk" for it in plan))

        tree = organizer.build_tree_preview(plan, dest)
        self.assertEqual(tree["files"], len(plan))

        before_files = {
            os.path.relpath(os.path.join(dp, fn), self.tmp)
            for dp, _ds, fns in os.walk(self.tmp)
            for fn in fns
        }

        apply_res = organizer.apply_plan(plan, opt, self.tmp)
        self.assertFalse(apply_res["errors"])
        self.assertEqual(apply_res["done"], len(plan))

        q = organizer.inspect_quarantine(dest)
        self.assertEqual(len(q["duplicates"]), 2)
        self.assertGreaterEqual(len(q["junk"]), 4)

        logs = organizer.list_logs(dest)
        self.assertEqual(len(logs), 1)
        self.assertFalse(logs[0]["undone"])

        undo_res = organizer.undo(logs[0]["path"])
        self.assertFalse(undo_res["errors"])
        self.assertEqual(undo_res["restored"], len(plan))

        after_files = {
            os.path.relpath(os.path.join(dp, fn), self.tmp)
            for dp, _ds, fns in os.walk(self.tmp)
            if organizer.LOG_DIR not in dp
            for fn in fns
        }
        self.assertEqual(before_files, after_files)

        html_p = os.path.join(self.tmp, "report.html")
        csv_p = os.path.join(self.tmp, "report.csv")
        insights.export_html_report(res, html_p)
        organizer.export_csv(res, csv_p, res.exact_groups + res.similar_groups)
        self.assertGreater(os.path.getsize(html_p), 2000)
        self.assertGreater(os.path.getsize(csv_p), 400)
        if res.search_index:
            res.search_index.close()


class TestSearchIndexAndCache(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.mkdtemp(prefix="drivetidy_test_speed_")

    def tearDown(self) -> None:
        _cleanup_cache_root(self.tmp)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_fts5_search_and_power_operators(self) -> None:
        now = time.time()
        files: list[scanner.FileRecord] = []
        exts = ["jpg", "pdf", "mp4", "docx", "mp3", "png", "zip", "py"]
        cats = [
            ("Photos", "Camera"), ("Documents", "PDF"), ("Videos", "Videos"),
            ("Documents", "Word"), ("Music", "Audio"), ("Photos", "Screenshots"),
            ("Archives", "Archives"), ("Code", "Source"),
        ]
        for i in range(10_000):
            k = i % len(exts)
            ext = exts[k]
            cat, sub = cats[k]
            yr = 2018 + (i % 9)
            folder = f"Folder_{i % 100}\\Sub_{i % 10}"
            if i == 1234:
                name, folder = "Invoice_2024_ACME_Final.pdf", "Cabinet\\Finance"
                ext, cat, sub, size, yr = "pdf", "Documents", "PDF", 85 * 1024 * 1024, 2024
                topic, cam, sharp = "Finance & Billing", None, None
            elif i == 2345:
                name, folder = "Invoice_2024_ACME_Backup.pdf", "Backup\\Old"
                ext, cat, sub, size, yr = "pdf", "Documents", "PDF", 85 * 1024 * 1024, 2024
                topic, cam, sharp = "Finance & Billing", None, None
            elif i == 3456:
                name, folder = "IMG_Sunset_Blurry.jpg", "DCIM\\Italy"
                ext, cat, sub, size, yr = "jpg", "Photos", "Camera", 4_200_000, 2025
                topic, cam, sharp = None, "iPhone 15 Pro", 8.5
            elif i == 4567:
                name, folder = "CV.pdf", "Career"
                ext, cat, sub, size, yr = "pdf", "Documents", "PDF", 120_000, 2025
                topic, cam, sharp = "Work & Career", None, None
            else:
                name = f"media_item_{i:05d}.{ext}"
                size = ((i * 7919) % 20_000_000) + 1024
                topic = None
                cam = "Canon EOS R6" if (cat == "Photos" and i % 10 == 0) else None
                sharp = 62.0 if cat == "Photos" else None

            rel = f"{folder}\\{name}"
            files.append(
                scanner.FileRecord(
                    path=f"E:\\{rel}",
                    rel=rel,
                    name=name,
                    ext=ext,
                    size=size,
                    mtime=now - (2026 - yr) * 365 * 86400,
                    category=cat,
                    subcategory=sub,
                    width=1920 if cat == "Photos" else None,
                    height=1080 if cat == "Photos" else None,
                    camera=cam,
                    has_gps=(i == 3456),
                    sharpness=sharp,
                    date_taken=datetime(yr, 6, 15),
                    date_source="exif" if cat == "Photos" else "filename",
                    doc_topic=topic,
                    _folder=folder,
                )
            )

        idx = SearchIndex(files, dup_paths={files[1234].path, files[2345].path})
        try:
            fts_out = idx.query("acme", sort_key="relevance")
            self.assertTrue(fts_out.used_fts)
            self.assertEqual(fts_out.total_matched, 2)

            q1 = idx.query("acme ext:pdf >50mb year:2024 -backup")
            self.assertEqual(q1.total_matched, 1)
            self.assertEqual(q1.files[0].name, "Invoice_2024_ACME_Final.pdf")

            q2 = idx.query("camera:iphone is:blurry is:gps in:italy")
            self.assertEqual(q2.total_matched, 1)
            self.assertEqual(q2.files[0].name, "IMG_Sunset_Blurry.jpg")

            q3 = idx.query("cv .pdf")
            self.assertTrue(any(f.name == "CV.pdf" for f in q3.files))

            idx.update_excluded([files[1234].path], True)
            q4 = idx.query("is:excluded")
            self.assertEqual(q4.total_matched, 1)
            self.assertEqual(q4.files[0].name, "Invoice_2024_ACME_Final.pdf")
        finally:
            idx.close()

    def test_persistent_incremental_metadata_cache(self) -> None:
        for i in range(16):
            sub = os.path.join(self.tmp, f"Album_{i % 4}")
            os.makedirs(sub, exist_ok=True)
            p = os.path.join(sub, f"Photo_2024_{i:02d}.jpg")
            im = Image.new("RGB", (640, 480), (40 + (i * 11) % 180, 90, 150))
            d = ImageDraw.Draw(im)
            d.rectangle([50 + i * 3, 60, 400, 360], fill=(240, 180, 60), outline=(255, 255, 255), width=4)
            im.save(p, "JPEG", quality=90)

        big_a = os.path.join(self.tmp, "Album_0", "BigVideo_2024.mp4")
        big_b = os.path.join(self.tmp, "Backup", "BigVideo_2024 - Copy.mp4")
        os.makedirs(os.path.dirname(big_b), exist_ok=True)
        payload = b"\x00\x00\x00\x18ftypmp42" + (b"0123456789ABCDEF" * 16384)
        for p in (big_a, big_b):
            with open(p, "wb") as fh:
                fh.write(payload)

        dest = os.path.join(self.tmp, "Organized")
        res_cold = engine.analyze(self.tmp, dest, similar=True, use_cache=True)
        res_warm = engine.analyze(self.tmp, dest, similar=True, use_cache=True)
        try:
            self.assertEqual(res_cold.cache_hits, 0)
            self.assertGreaterEqual(res_cold.cache_misses, 16)
            self.assertEqual(len(res_cold.exact_groups), 1)

            self.assertGreaterEqual(res_warm.cache_hits, 16)
            self.assertEqual(res_warm.cache_misses, 0)
            self.assertEqual(len(res_warm.exact_groups), 1)

            target = os.path.join(self.tmp, "Album_0", "Photo_2024_00.jpg")
            Image.new("RGB", (800, 600), (20, 200, 120)).save(target, "JPEG", quality=92)
            res_inc = engine.analyze(self.tmp, dest, similar=True, use_cache=True)
            try:
                self.assertEqual(res_inc.cache_misses, 1)
                self.assertGreaterEqual(res_inc.cache_hits, 15)
            finally:
                if res_inc.search_index:
                    res_inc.search_index.close()
        finally:
            if res_cold.search_index:
                res_cold.search_index.close()
            if res_warm.search_index:
                res_warm.search_index.close()


class TestResilienceAndDisconnectRecovery(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.mkdtemp(prefix="drivetidy_test_resilience_")
        for i in range(25):
            sub = os.path.join(self.tmp, f"dir_{i % 5}")
            os.makedirs(sub, exist_ok=True)
            with open(os.path.join(sub, f"doc_{i:02d}.txt"), "wb") as fh:
                fh.write(f"payload-{i}-".encode() * 200)

    def tearDown(self) -> None:
        _cleanup_cache_root(self.tmp)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_exception_classification(self) -> None:
        cases = [
            (PermissionError(13, "denied"), "Permission denied"),
            (OSError(errno.ENOSPC, "no space"), "Destination drive full"),
            (OSError(errno.ENODEV, "no dev"), "Drive disconnected / I/O error"),
            (OSError(errno.EBUSY, "busy"), "File in use"),
            (OSError(errno.ENAMETOOLONG, "too long"), "Path too long"),
            (FileExistsError("exists"), "Target already exists"),
            (FileNotFoundError("gone"), "File no longer found"),
            (MemoryError(), "Low memory"),
        ]
        for exc, expected_cat in cases:
            entry = classify_error(exc, r"E:\test\file.jpg", "Moving file")
            self.assertEqual(entry.category, expected_cat)
            self.assertTrue(entry.message and entry.suggestion)

        e_unplug = OSError(22, "device gone")
        e_unplug.winerror = 1167  # type: ignore[attr-defined]
        self.assertEqual(classify_error(e_unplug).category, "Drive disconnected / I/O error")

        e_lock = OSError(13, "sharing")
        e_lock.winerror = 32  # type: ignore[attr-defined]
        self.assertEqual(classify_error(e_lock).category, "File in use")

    def test_manual_pause_and_cancel_while_paused(self) -> None:
        ctrl = JobControl()
        entered_pause = threading.Event()
        result = {"cancelled": False}

        def on_state(state: str, _reason: str, _detail: str) -> None:
            if state == "paused":
                entered_pause.set()

        ctrl.on_state = on_state

        def worker() -> None:
            try:
                for i in range(100):
                    ctrl.checkpoint(f"item_{i}")
                    time.sleep(0.01)
            except Cancelled:
                result["cancelled"] = True

        t = threading.Thread(target=worker)
        t.start()
        time.sleep(0.05)
        ctrl.pause("user", "Testing pause")
        self.assertTrue(entered_pause.wait(1.0))
        self.assertTrue(ctrl.is_paused)
        ctrl.cancel()
        t.join(timeout=2.0)
        self.assertFalse(t.is_alive())
        self.assertTrue(result["cancelled"])

    def test_disconnect_auto_pause_and_auto_resume_scan(self) -> None:
        online = {"ok": False}
        states: list[str] = []
        disconnected_ev = threading.Event()

        def probe(path: str, must_exist: bool) -> bool:
            if not online["ok"]:
                return False
            return os.path.exists(path) if must_exist else True

        def on_state(state: str, _reason: str, _detail: str) -> None:
            states.append(state)
            if state == "disconnected":
                disconnected_ev.set()

        ctrl = JobControl(
            auto_resume=True,
            on_state=on_state,
            check_interval=0.01,
            reconnect_settle=0.2,
            health_probe=probe,
        )
        out: dict = {}

        def run_scan() -> None:
            out["res"] = scanner.scan(self.tmp, control=ctrl, similar_images=False)

        t = threading.Thread(target=run_scan)
        t.start()
        self.assertTrue(disconnected_ev.wait(2.0))
        self.assertTrue(ctrl.is_paused and ctrl.pause_reason == "disconnected")

        ok, msg = ctrl.resume()
        self.assertFalse(ok)
        self.assertIn("still not reachable", msg.lower())

        online["ok"] = True
        t.join(timeout=5.0)
        self.assertFalse(t.is_alive())
        self.assertEqual(len(out["res"].files), 25)
        self.assertEqual(ctrl.disconnect_recoveries, 1)
        self.assertIn("reconnecting", states)
        self.assertTrue(any(e.severity == "recovered" for e in ctrl.errors))

    def test_apply_plan_disconnect_flush_and_undo(self) -> None:
        dest = os.path.join(self.tmp, "Organized")
        res = engine.analyze(self.tmp, dest, similar=False, use_cache=False)
        opt = organizer.Options(dest_root=dest, mode="copy")
        plan = organizer.build_plan(res, opt, set())
        self.assertEqual(len(plan), 25)

        online = {"ok": True}
        paused_ev = threading.Event()
        ctrl = JobControl(
            auto_resume=False,
            check_interval=0.01,
            health_probe=lambda _p, _m: online["ok"],
        )
        ctrl.on_state = lambda state, _r, _d: paused_ev.set() if state == "disconnected" else None

        def prog(_phase: str, done: int, _total: int, _msg: str) -> None:
            if done == 10 and online["ok"]:
                online["ok"] = False

        out: dict = {}
        t = threading.Thread(target=lambda: out.__setitem__("r", organizer.apply_plan(plan, opt, self.tmp, progress=prog, control=ctrl)))
        t.start()
        self.assertTrue(paused_ev.wait(3.0))

        time.sleep(0.15)
        logs = organizer.list_logs(dest)
        self.assertEqual(len(logs), 1)
        self.assertGreaterEqual(logs[0]["count"], 9)

        online["ok"] = True
        ok, _ = ctrl.resume()
        self.assertTrue(ok)
        t.join(timeout=8.0)
        self.assertFalse(t.is_alive())

        r = out["r"]
        self.assertEqual(r["done"], 25)
        self.assertFalse(r["errors"])
        self.assertEqual(r["recoveries"], 1)

        for _dp, _ds, fns in os.walk(dest):
            for fn in fns:
                self.assertFalse(fn.endswith(".drivetidy_part"))

        u = organizer.undo(r["log"])
        self.assertEqual(u["restored"], 25)
        self.assertFalse(u["errors"])
        if res.search_index:
            res.search_index.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
