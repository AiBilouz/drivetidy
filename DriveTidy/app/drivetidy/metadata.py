"""Metadata extraction: EXIF, GPS coordinates, image sharpness (blur detection),
dates from filenames, MP4/MOV creation time & duration, screenshot / messaging-app
detection, perceptual hashing, audio tags, and lightweight PDF inspection."""
from __future__ import annotations

import re
import struct
from datetime import datetime, timezone

try:
    from PIL import Image, ImageFilter, ImageOps, ImageStat
    Image.MAX_IMAGE_PIXELS = 300_000_000
    try:  # optional HEIC/HEIF support (iPhone photos)
        from pillow_heif import register_heif_opener
        register_heif_opener()
    except Exception:  # pragma: no cover
        pass
    HAVE_PIL = True
except Exception:  # pragma: no cover
    HAVE_PIL = False

try:
    import mutagen  # optional, for Music/Artist/Album
    HAVE_MUTAGEN = True
except Exception:  # pragma: no cover
    HAVE_MUTAGEN = False

_DATE_RE = re.compile(
    r"(?<!\d)((?:19[7-9]\d|20\d{2}))[-_. ]?(0[1-9]|1[0-2])[-_. ]?(0[1-9]|[12]\d|3[01])(?!\d)"
)
_MESSAGING_RE = re.compile(r"^(IMG|VID|AUD|PTT|DOC|STK)-\d{8}-WA\d+", re.IGNORECASE)
_TELEGRAM_RE = re.compile(r"^(photo|video|document)_\d{4}-\d{2}-\d{2}_\d{2}-\d{2}-\d{2}", re.IGNORECASE)
_SIGNAL_RE = re.compile(r"^signal-\d{4}-\d{2}-\d{2}-\d{6}", re.IGNORECASE)
_MESSENGER_RE = re.compile(r"^(received_\d{8,}|FB_IMG_\d{8,})", re.IGNORECASE)
_SCREENSHOT_RE = re.compile(
    r"(screenshot|screen shot|screen_shot|capture d.?[ée]cran|bildschirmfoto|"
    r"captura de pantalla|scrnli|snip|cleanshot|rpreplay)",
    re.IGNORECASE,
)
_DRONE_ACTION_RE = re.compile(r"^(DJI_|GOPR\d+|GX\d+|GH\d+|GP\d+|VID_.*INSTA360|LRV_)", re.IGNORECASE)

_SCREEN_SIZES = {
    (1920, 1080), (1366, 768), (1536, 864), (1440, 900), (1280, 720), (1280, 800),
    (1600, 900), (2560, 1440), (2560, 1600), (2880, 1800), (3840, 2160), (1920, 1200),
    (3024, 1964), (3456, 2234), (1170, 2532), (1179, 2556), (1284, 2778), (1290, 2796),
    (1125, 2436), (1242, 2688), (828, 1792), (750, 1334), (1080, 2400), (1080, 2340),
    (1080, 1920), (1440, 3200), (1440, 3120), (720, 1600), (1080, 2408), (1220, 2712),
    (1206, 2622), (1320, 2868),
}

_LAPLACIAN_KERNEL = None
if HAVE_PIL:
    _LAPLACIAN_KERNEL = ImageFilter.Kernel(
        size=(3, 3),
        kernel=(0, 1, 0, 1, -4, 1, 0, 1, 0),
        scale=1,
        offset=128,
    )

_PDF_DATE_RE = re.compile(rb"/CreationDate\s*\(D:(\d{4})(\d{2})(\d{2})")
_PDF_TITLE_RE = re.compile(rb"/Title\s*\(([^)]{1,160})\)")
_PDF_AUTHOR_RE = re.compile(rb"/Author\s*\(([^)]{1,120})\)")
_PDF_PAGES_RE = re.compile(rb"/Count\s+(\d{1,5})\b")


def _max_year() -> int:
    return datetime.now().year + 1


def date_from_name(name: str) -> datetime | None:
    m = _DATE_RE.search(name)
    if not m:
        return None
    y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
    if y > _max_year():
        return None
    try:
        return datetime(y, mo, d)
    except ValueError:
        return None


def _parse_exif_date(s) -> datetime | None:
    if not s:
        return None
    if isinstance(s, bytes):
        s = s.decode(errors="ignore")
    s = str(s).strip().replace("\x00", "")
    for fmt in ("%Y:%m:%d %H:%M:%S", "%Y-%m-%d %H:%M:%S", "%Y:%m:%d"):
        try:
            dt = datetime.strptime(s[:19] if "%H" in fmt else s[:10], fmt)
            if 1970 <= dt.year <= _max_year():
                return dt
        except ValueError:
            continue
    return None


def _dms_to_deg(vals, ref) -> float | None:
    try:
        if not vals or len(vals) < 3:
            return None
        d, m, s = (float(vals[0]), float(vals[1]), float(vals[2]))
        deg = d + m / 60.0 + s / 3600.0
        if isinstance(ref, bytes):
            ref = ref.decode(errors="ignore")
        if str(ref).upper().startswith(("S", "W")):
            deg = -deg
        if -180.0 <= deg <= 180.0:
            return round(deg, 5)
    except Exception:
        pass
    return None


def _parse_gps(gps_ifd) -> tuple[float, float] | None:
    if not gps_ifd:
        return None
    lat = _dms_to_deg(gps_ifd.get(2), gps_ifd.get(1))
    lon = _dms_to_deg(gps_ifd.get(4), gps_ifd.get(3))
    if lat is not None and lon is not None and -90.0 <= lat <= 90.0:
        return (lat, lon)
    return None


def format_gps(coords: tuple[float, float] | None) -> str:
    if not coords:
        return ""
    lat, lon = coords
    ns = "N" if lat >= 0 else "S"
    ew = "E" if lon >= 0 else "W"
    return f"{abs(lat):.4f}° {ns}, {abs(lon):.4f}° {ew}"


def image_info(path: str, want_hash: bool = True, want_sharpness: bool = True) -> dict:
    """Return dict(width, height, date_taken, camera, has_gps, gps_coords, dhash, sharpness). Never raises."""
    out: dict = {}
    if not HAVE_PIL:
        return out
    try:
        with Image.open(path) as im:
            out["width"], out["height"] = im.size
            try:
                exif = im.getexif()
            except Exception:
                exif = None
            if exif:
                make = str(exif.get(271, "") or "").strip("\x00 ").strip()
                model = str(exif.get(272, "") or "").strip("\x00 ").strip()
                if model and make and model.lower().startswith(make.lower().split()[0]):
                    camera = model
                else:
                    camera = f"{make} {model}".strip()
                if camera:
                    out["camera"] = camera
                dt = None
                try:
                    sub = exif.get_ifd(0x8769)
                    dt = _parse_exif_date(sub.get(36867)) or _parse_exif_date(sub.get(36868))
                except Exception:
                    pass
                dt = dt or _parse_exif_date(exif.get(306))
                if dt:
                    out["date_taken"] = dt
                try:
                    gps = exif.get_ifd(0x8825)
                    if gps:
                        out["has_gps"] = True
                        coords = _parse_gps(gps)
                        if coords:
                            out["gps_coords"] = coords
                except Exception:
                    pass
            if want_hash or want_sharpness:
                work = _prep_small_gray(im)
                if work is not None:
                    if want_hash:
                        out["dhash"] = _dhash_from_gray(work)
                    if want_sharpness:
                        out["sharpness"] = _sharpness_from_gray(work)
    except Exception:
        pass
    return out


def _prep_small_gray(im) -> Image.Image | None:
    """Fast decode into a compact normalized grayscale image for dHash & sharpness."""
    try:
        try:
            im.draft("L", (384, 384))  # fast JPEG downscale while decoding
        except Exception:
            pass
        try:
            im = ImageOps.exif_transpose(im)
        except Exception:
            pass
        g = im.convert("L")
        if max(g.size) > 384:
            g.thumbnail((384, 384), Image.Resampling.BILINEAR)
        return g
    except Exception:
        return None


def _dhash_from_gray(g: Image.Image) -> int | None:
    """64-bit difference hash, robust to resizing / recompression."""
    try:
        small = g.resize((9, 8), Image.Resampling.BILINEAR)
        px = list(small.getdata())
        h = 0
        for row in range(8):
            base = row * 9
            for col in range(8):
                h = (h << 1) | (1 if px[base + col] > px[base + col + 1] else 0)
        return h
    except Exception:
        return None


def _sharpness_from_gray(g: Image.Image) -> float | None:
    """Estimate visual sharpness (0..100 scale) via Laplacian edge variance."""
    if _LAPLACIAN_KERNEL is None:
        return None
    try:
        w, h = g.size
        if w < 16 or h < 16:
            return None
        # Focus on central 80% to ignore letterbox borders
        mx, my = int(w * 0.1), int(h * 0.1)
        crop = g.crop((mx, my, max(mx + 8, w - mx), max(my + 8, h - my)))
        edges = crop.filter(_LAPLACIAN_KERNEL)
        var = ImageStat.Stat(edges).var[0]
        # Map variance to intuitive 0..100 score (typical sharp photo ~45-95, blurry < 16)
        score = min(100.0, round((var ** 0.5) * 2.2, 1))
        return score
    except Exception:
        return None


def _dhash(im) -> int | None:
    """Backwards-compatible dHash wrapper."""
    g = _prep_small_gray(im)
    return _dhash_from_gray(g) if g is not None else None


def video_info(path: str) -> dict:
    """Read creation_time and duration (seconds) from the mvhd atom of MP4/MOV/3GP files."""
    out: dict = {}
    try:
        with open(path, "rb") as f:
            f.seek(0, 2)
            end = f.tell()
            moov = _find_atom(f, 0, end, b"moov")
            if not moov:
                return out
            mvhd = _find_atom(f, moov[0], moov[1], b"mvhd")
            if not mvhd:
                return out
            f.seek(mvhd[0])
            hdr = f.read(32)
            if len(hdr) < 24:
                return out
            version = hdr[0]
            if version == 1 and len(hdr) >= 32:
                secs, _mod, timescale, duration = struct.unpack(">QQIQ", hdr[4:32])
            else:
                secs, _mod, timescale, duration = struct.unpack(">IIII", hdr[4:20])
            if secs > 0:
                ts = secs - 2082844800  # 1904 epoch -> unix
                if ts > 0:
                    dt = datetime.fromtimestamp(ts, timezone.utc).replace(tzinfo=None)
                    if 1990 <= dt.year <= _max_year():
                        out["date_taken"] = dt
            if timescale > 0 and duration > 0:
                dur = duration / timescale
                if 0 < dur < 86400 * 7:
                    out["duration"] = round(dur, 1)
    except Exception:
        pass
    return out


def video_creation_time(path: str) -> datetime | None:
    return video_info(path).get("date_taken")


def _find_atom(f, start: int, end: int, name: bytes):
    pos = start
    while pos + 8 <= end:
        f.seek(pos)
        hdr = f.read(8)
        if len(hdr) < 8:
            return None
        size, typ = struct.unpack(">I4s", hdr)
        hsize = 8
        if size == 1:
            ext = f.read(8)
            if len(ext) < 8:
                return None
            size = struct.unpack(">Q", ext)[0]
            hsize = 16
        elif size == 0:
            size = end - pos
        if size < hsize:
            return None
        if typ == name:
            return (pos + hsize, pos + size)
        pos += size
    return None


def audio_tags(path: str) -> dict:
    if not HAVE_MUTAGEN:
        return {}
    try:
        f = mutagen.File(path, easy=True)
        if not f:
            return {}
        out: dict = {}
        if getattr(f, "info", None) and getattr(f.info, "length", None):
            out["duration"] = round(float(f.info.length), 1)
        if f.tags:
            def first(k: str) -> str:
                v = f.tags.get(k)
                return str(v[0]).strip() if v else ""
            out["artist"] = first("albumartist") or first("artist")
            out["album"] = first("album")
            out["title"] = first("title")
            date_str = first("date") or first("year")
            if date_str:
                m = re.match(r"((?:19|20)\d{2})", date_str)
                if m:
                    out["year"] = int(m.group(1))
        return out
    except Exception:
        return {}


def pdf_info(path: str) -> dict:
    """Lightweight pure-Python inspection of PDF metadata (first/last 64KB)."""
    out: dict = {}
    try:
        with open(path, "rb") as fh:
            head = fh.read(65536)
            if not head.startswith(b"%PDF-"):
                return out
            fh.seek(0, 2)
            size = fh.tell()
            tail = b""
            if size > 65536:
                fh.seek(max(65536, size - 65536))
                tail = fh.read(65536)
            blob = head + b"\n" + tail
            m = _PDF_DATE_RE.search(blob)
            if m:
                y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
                if 1990 <= y <= _max_year():
                    try:
                        out["date_taken"] = datetime(y, mo, d)
                    except ValueError:
                        pass
            tm = _PDF_TITLE_RE.search(blob)
            if tm:
                title = tm.group(1).decode("latin-1", errors="ignore").strip()
                if title and not title.startswith("\xfe\xff"):
                    out["title"] = title
            am = _PDF_AUTHOR_RE.search(blob)
            if am:
                author = am.group(1).decode("latin-1", errors="ignore").strip()
                if author and not author.startswith("\xfe\xff"):
                    out["author"] = author
            pm = _PDF_PAGES_RE.findall(blob)
            if pm:
                counts = [int(x) for x in pm if 1 <= int(x) <= 50000]
                if counts:
                    out["pages"] = max(counts)
    except Exception:
        pass
    return out


def image_kind(name: str, info: dict, ext: str) -> str:
    """Smart sub-classification of a picture."""
    if _MESSAGING_RE.match(name):
        return "WhatsApp"
    if _TELEGRAM_RE.match(name):
        return "Telegram"
    if _SIGNAL_RE.match(name):
        return "Signal"
    if _MESSENGER_RE.match(name):
        return "Social & Messenger"
    if _SCREENSHOT_RE.search(name):
        return "Screenshots"
    w, h = info.get("width"), info.get("height")
    if ext in ("png", "webp") and not info.get("camera") and w and h:
        if (w, h) in _SCREEN_SIZES or (h, w) in _SCREEN_SIZES:
            return "Screenshots"
    if info.get("camera"):
        return "Camera"
    if w and h and max(w, h) < 400:
        return "Small images & icons"
    return "Other pictures"


def messaging_kind(name: str) -> str | None:
    if _MESSAGING_RE.match(name):
        return "WhatsApp"
    if _TELEGRAM_RE.match(name):
        return "Telegram"
    if _SIGNAL_RE.match(name):
        return "Signal"
    if _MESSENGER_RE.match(name):
        return "Social & Messenger"
    return None


def is_drone_or_action(name: str) -> bool:
    return bool(_DRONE_ACTION_RE.match(name))


def format_duration(seconds: float | None) -> str:
    if not seconds or seconds <= 0:
        return ""
    total = int(round(seconds))
    h, rem = divmod(total, 3600)
    m, s = divmod(rem, 60)
    if h:
        return f"{h}:{m:02d}:{s:02d}"
    return f"{m}:{s:02d}"
