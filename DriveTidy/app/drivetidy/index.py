"""High-speed indexing and search engine built on bundled SQLite 3.55 + FTS5:

1. MetadataCache — Persistent WAL-mode SQLite incremental index cache
   (%LOCALAPPDATA%/DriveTidy/index_cache.db) keyed by (root, rel_path) with
   (size, mtime_ns) fingerprinting. Repeat scans skip EXIF, dHash, sharpness,
   PDF/video/audio parsing, and BLAKE2b hashing for all unchanged files.

2. SearchIndex — In-memory SQLite FTS5 (trigram tokenizer + BM25 ranking)
   combined with composite B-Tree indexes and bitmask flags for sub-millisecond
   full-text, substring, and structured power-query filtering (ext:, >50mb,
   year:2024, in:, camera:, topic:, is:blurry, -exclude).
"""
from __future__ import annotations

import os
import re
import sqlite3
import time
from dataclasses import dataclass, field
from datetime import datetime
from typing import TYPE_CHECKING

from .resilience import get_logger, log_dir

if TYPE_CHECKING:
    from .scanner import FileRecord, ScanResult

# Bitmask flags for O(1) SQLite chip filtering
FLAG_LARGE = 1 << 0
FLAG_STALE = 1 << 1
FLAG_DUP = 1 << 2
FLAG_JUNK = 1 << 3
FLAG_BLURRY = 1 << 4
FLAG_GPS = 1 << 5
FLAG_SCREEN = 1 << 6
FLAG_SMART_DOC = 1 << 7
FLAG_EXCLUDED = 1 << 8
FLAG_BUNDLE = 1 << 9

CHIP_TO_FLAG = {
    "large": FLAG_LARGE,
    "stale": FLAG_STALE,
    "dups": FLAG_DUP,
    "junk": FLAG_JUNK,
    "blurry": FLAG_BLURRY,
    "gps": FLAG_GPS,
    "screens": FLAG_SCREEN,
    "smart_docs": FLAG_SMART_DOC,
    "excluded": FLAG_EXCLUDED,
    "bundle": FLAG_BUNDLE,
}

_LARGE_BYTES = 50 * 1024 * 1024
_STALE_SECS = 2 * 365 * 24 * 3600

_SIZE_RE = re.compile(r"^(>=|<=|>|<)?(\d+(?:\.\d+)?)\s*(b|kb|k|mb|m|gb|g|tb|t)?$", re.IGNORECASE)
_YEAR_RANGE_RE = re.compile(r"^((?:19|20)\d{2})\.\.((?:19|20)\d{2})$")
_SIZE_UNITS = {
    "": 1, "b": 1, "k": 1024, "kb": 1024, "m": 1024 ** 2, "mb": 1024 ** 2,
    "g": 1024 ** 3, "gb": 1024 ** 3, "t": 1024 ** 4, "tb": 1024 ** 4,
}


def _cache_db_path() -> str:
    return os.path.join(log_dir(), "index_cache.db")


def _root_key(root: str) -> str:
    return os.path.normcase(os.path.abspath(root))


# --------------------------------------------------------------------------- Persistent Incremental Cache
class MetadataCache:
    """SQLite WAL-mode persistent fingerprint cache for instant repeat scans & hashing."""

    _SCHEMA = """
    CREATE TABLE IF NOT EXISTS file_cache (
        root_key     TEXT NOT NULL,
        rel          TEXT NOT NULL,
        size         INTEGER NOT NULL,
        mtime_ns     INTEGER NOT NULL,
        subcategory  TEXT,
        width        INTEGER,
        height       INTEGER,
        camera       TEXT,
        has_gps      INTEGER,
        gps_lat      REAL,
        gps_lon      REAL,
        sharpness    REAL,
        duration     REAL,
        date_ts      REAL,
        date_source  TEXT,
        dhash_hex    TEXT,
        artist       TEXT,
        album        TEXT,
        title        TEXT,
        pages        INTEGER,
        partial_hash TEXT,
        full_hash    TEXT,
        PRIMARY KEY (root_key, rel)
    ) WITHOUT ROWID;
    """

    def __init__(self, db_path: str | None = None):
        self.db_path = db_path or _cache_db_path()

    def _connect(self) -> sqlite3.Connection:
        con = sqlite3.connect(self.db_path, timeout=10.0)
        con.execute("PRAGMA journal_mode=WAL")
        con.execute("PRAGMA synchronous=NORMAL")
        con.execute("PRAGMA temp_store=MEMORY")
        con.execute("PRAGMA cache_size=-32000")
        con.execute(self._SCHEMA)
        return con

    def load_root(self, root: str) -> dict[str, tuple]:
        """Bulk-load all cached entries for `root` into a fast dict: rel_lower -> row."""
        rkey = _root_key(root)
        out: dict[str, tuple] = {}
        try:
            with self._connect() as con:
                cur = con.execute(
                    "SELECT rel, size, mtime_ns, subcategory, width, height, camera, has_gps, "
                    "gps_lat, gps_lon, sharpness, duration, date_ts, date_source, dhash_hex, "
                    "artist, album, title, pages, partial_hash, full_hash "
                    "FROM file_cache WHERE root_key = ?",
                    (rkey,),
                )
                for row in cur:
                    out[row[0]] = row
        except Exception as e:
            get_logger().warning("MetadataCache load skipped (%s)", e)
        return out

    @staticmethod
    def apply_cached(rec: FileRecord, row: tuple, want_hash: bool = True) -> bool:
        """Apply cached metadata to `rec` if (size, mtime_ns) matches.

        Returns True on cache hit (metadata already populated), False if rec needs disk read.
        """
        (_rel, c_size, c_mtime_ns, sub, w, h, cam, has_gps, lat, lon, sharp, dur,
         date_ts, date_src, dhash_hex, artist, album, title, pages, phash, fhash) = row
        if c_size != rec.size or c_mtime_ns != rec.mtime_ns:
            return False

        # Always restore cached file hashes even if media metadata isn't applicable
        if phash:
            rec.partial_hash = phash
        if fhash:
            rec.full_hash = fhash

        # If caller wants perceptual dHash for an image, require dhash_hex (unless tiny/RAW)
        if want_hash and rec.category == "Photos" and rec.subcategory != "RAW" and dhash_hex is None and w:
            return False

        if sub:
            rec.subcategory = sub
        rec.width = w
        rec.height = h
        rec.camera = cam
        rec.has_gps = bool(has_gps)
        if lat is not None and lon is not None:
            rec.gps_coords = (lat, lon)
        rec.sharpness = sharp
        rec.duration = dur
        if date_ts is not None:
            try:
                rec.date_taken = datetime.fromtimestamp(date_ts)
            except (OSError, ValueError):
                rec.date_taken = None
        if date_src:
            rec.date_source = date_src
        if dhash_hex:
            try:
                rec.dhash = int(dhash_hex, 16)
            except ValueError:
                rec.dhash = None
        rec.artist = artist or ""
        rec.album = album or ""
        rec.title = title or ""
        rec.pages = pages
        return True

    def save_root(self, root: str, files: list[FileRecord]) -> None:
        """Upsert all analyzed files for `root` in a single fast SQLite transaction."""
        rkey = _root_key(root)
        rows = []
        for f in files:
            if f.junk_reason:
                continue
            lat, lon = f.gps_coords if f.gps_coords else (None, None)
            date_ts = f.date_taken.timestamp() if f.date_taken is not None else None
            dhash_hex = f"{f.dhash:016x}" if f.dhash is not None else None
            rows.append((
                rkey, f.rel.lower(), f.size, f.mtime_ns, f.subcategory,
                f.width, f.height, f.camera, 1 if f.has_gps else 0,
                lat, lon, f.sharpness, f.duration, date_ts, f.date_source,
                dhash_hex, f.artist, f.album, f.title, f.pages,
                f.partial_hash, f.full_hash,
            ))
        try:
            with self._connect() as con:
                con.execute("BEGIN")
                con.execute("DELETE FROM file_cache WHERE root_key = ?", (rkey,))
                con.executemany(
                    "INSERT INTO file_cache VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    rows,
                )
                con.commit()
        except Exception as e:
            get_logger().warning("MetadataCache save skipped (%s)", e)

    def stats(self) -> tuple[int, int]:
        """Return (cached_entries_count, db_size_bytes)."""
        if not os.path.isfile(self.db_path):
            return (0, 0)
        try:
            sz = os.path.getsize(self.db_path)
            with self._connect() as con:
                cnt = con.execute("SELECT COUNT(*) FROM file_cache").fetchone()[0]
            return (int(cnt), sz)
        except Exception:
            return (0, 0)

    def clear(self) -> None:
        try:
            if os.path.isfile(self.db_path):
                with self._connect() as con:
                    con.execute("DELETE FROM file_cache")
                    con.commit()
                    con.execute("VACUUM")
        except Exception:
            pass


# --------------------------------------------------------------------------- Power Search Query Parser
@dataclass
class ParsedQuery:
    pos_terms: list[str] = field(default_factory=list)
    neg_terms: list[str] = field(default_factory=list)
    exts: set[str] = field(default_factory=set)
    min_size: int | None = None
    max_size: int | None = None
    year_min: int | None = None
    year_max: int | None = None
    in_folders: list[str] = field(default_factory=list)
    categories: list[str] = field(default_factory=list)
    cameras: list[str] = field(default_factory=list)
    topics: list[str] = field(default_factory=list)
    req_flags: int = 0
    neg_flags: int = 0

    @property
    def has_text_terms(self) -> bool:
        return bool(self.pos_terms)


def _parse_size_expr(expr: str) -> tuple[str, int] | None:
    m = _SIZE_RE.match(expr.strip())
    if not m:
        return None
    op = m.group(1) or ">="
    num = float(m.group(2))
    unit = (m.group(3) or "").lower()
    if not unit and op in (">", "<", ">=", "<="):
        # Bare number with comparator defaults to MB if small? No, bytes is safer; support explicit units!
        pass
    mult = _SIZE_UNITS.get(unit, 1)
    return op, int(num * mult)


def parse_query(raw: str) -> ParsedQuery:
    """Parse Spotlight/Everything-style search queries with smart inline operators."""
    pq = ParsedQuery()
    raw = raw.strip()
    if not raw:
        return pq

    # Tokenize respecting quoted phrases
    tokens = re.findall(r'-?"[^"]+"|\S+', raw)
    for tok in tokens:
        neg = False
        if tok.startswith("-") and len(tok) > 1:
            neg = True
            tok = tok[1:]
        if tok.startswith('"') and tok.endswith('"') and len(tok) >= 2:
            phrase = tok[1:-1].strip().lower()
            if phrase:
                (pq.neg_terms if neg else pq.pos_terms).append(phrase)
            continue

        low = tok.lower()

        # Bare extension shorthand e.g. ".pdf"
        if low.startswith(".") and len(low) >= 2 and low[1:].isalnum():
            if neg:
                pq.neg_terms.append(low)
            else:
                pq.exts.add(low[1:])
            continue

        # Size comparator shorthand e.g. ">50mb", "<500kb"
        if low[0] in (">", "<") and not neg:
            parsed_sz = _parse_size_expr(low)
            if parsed_sz:
                op, val = parsed_sz
                if op in (">", ">="):
                    pq.min_size = val if pq.min_size is None else max(pq.min_size, val)
                else:
                    pq.max_size = val if pq.max_size is None else min(pq.max_size, val)
                continue

        # Year range shorthand e.g. "2022..2024"
        ym = _YEAR_RANGE_RE.match(low)
        if ym and not neg:
            y1, y2 = int(ym.group(1)), int(ym.group(2))
            pq.year_min, pq.year_max = min(y1, y2), max(y1, y2)
            continue

        # Key:value operators
        if ":" in low:
            key, val = low.split(":", 1)
            val = val.strip()
            if not val:
                continue
            if key in ("ext", "type") and not neg:
                for e in val.split(","):
                    e = e.strip().lstrip(".")
                    if e:
                        pq.exts.add(e)
                continue
            if key == "size" and not neg:
                parsed_sz = _parse_size_expr(val)
                if parsed_sz:
                    op, bval = parsed_sz
                    if op in (">", ">="):
                        pq.min_size = bval
                    else:
                        pq.max_size = bval
                    continue
            if key == "year" and not neg:
                ym2 = _YEAR_RANGE_RE.match(val)
                if ym2:
                    y1, y2 = int(ym2.group(1)), int(ym2.group(2))
                    pq.year_min, pq.year_max = min(y1, y2), max(y1, y2)
                    continue
                if val.isdigit() and len(val) == 4:
                    y = int(val)
                    pq.year_min = pq.year_max = y
                    continue
            if key in ("in", "folder", "dir", "path") and not neg:
                pq.in_folders.append(val)
                continue
            if key in ("cat", "category") and not neg:
                pq.categories.append(val)
                continue
            if key in ("cam", "camera") and not neg:
                pq.cameras.append(val)
                continue
            if key in ("topic", "doc") and not neg:
                pq.topics.append(val)
                continue
            if key == "is":
                alias = {
                    "dup": "dups", "duplicate": "dups", "duplicates": "dups",
                    "blur": "blurry", "blurry": "blurry",
                    "screen": "screens", "screenshot": "screens", "screenshots": "screens",
                    "doc": "smart_docs", "smart": "smart_docs",
                    "project": "bundle", "protected": "bundle", "bundle": "bundle",
                }.get(val, val)
                flag = CHIP_TO_FLAG.get(alias)
                if flag:
                    if neg:
                        pq.neg_flags |= flag
                    else:
                        pq.req_flags |= flag
                    continue

        (pq.neg_terms if neg else pq.pos_terms).append(low)

    return pq


# --------------------------------------------------------------------------- Sub-Millisecond FTS5 Search Index
@dataclass
class SearchOutput:
    files: list[FileRecord]
    total_matched: int
    total_size: int
    elapsed_ms: float
    used_fts: bool = False


class SearchIndex:
    """In-memory SQLite FTS5 trigram + composite B-Tree index for sub-millisecond search."""

    def __init__(self, files: list[FileRecord], dup_paths: set[str] | None = None):
        t0 = time.perf_counter()
        self.files = files
        self._path_to_id: dict[str, int] = {}
        self.con = sqlite3.connect(":memory:", check_same_thread=False)
        self.con.execute("PRAGMA synchronous=OFF")
        self.con.execute("PRAGMA journal_mode=OFF")
        self.con.execute("PRAGMA temp_store=MEMORY")
        self._has_fts = False
        self._build(files, dup_paths or set())
        self.build_ms = round((time.perf_counter() - t0) * 1000.0, 2)

    def _build(self, files: list[FileRecord], dup_paths: set[str]) -> None:
        con = self.con
        con.execute("""
            CREATE TABLE files_idx (
                id          INTEGER PRIMARY KEY,
                name_low    TEXT NOT NULL,
                rel_low     TEXT NOT NULL,
                ext         TEXT NOT NULL,
                cat_key     TEXT NOT NULL,
                cat_low     TEXT NOT NULL,
                meta_low    TEXT NOT NULL,
                camera_low  TEXT NOT NULL,
                topic_low   TEXT NOT NULL,
                size        INTEGER NOT NULL,
                best_ts     REAL NOT NULL,
                year        INTEGER NOT NULL,
                sharpness   REAL,
                flags       INTEGER NOT NULL
            )
        """)
        try:
            con.execute(
                "CREATE VIRTUAL TABLE files_fts USING fts5("
                "name, rel, meta, content='', tokenize='trigram')"
            )
            self._has_fts = True
        except sqlite3.OperationalError:
            self._has_fts = False

        now_ts = time.time()
        idx_rows = []
        fts_rows = []
        for i, f in enumerate(files):
            self._path_to_id[f.path] = i
            cat_key = "Junk" if f.junk_reason else f.category
            flags = 0
            if f.size >= _LARGE_BYTES:
                flags |= FLAG_LARGE
            if (now_ts - f.mtime) >= _STALE_SECS:
                flags |= FLAG_STALE
            if f.path in dup_paths:
                flags |= FLAG_DUP
            if f.junk_reason:
                flags |= FLAG_JUNK
            if f.is_blurry:
                flags |= FLAG_BLURRY
            if f.has_gps:
                flags |= FLAG_GPS
            if f.subcategory in ("Screenshots", "Screen recordings"):
                flags |= FLAG_SCREEN
            if f.doc_topic:
                flags |= FLAG_SMART_DOC
            if f.excluded:
                flags |= FLAG_EXCLUDED
            if f.bundle_path:
                flags |= FLAG_BUNDLE

            name_low = f.name.lower()
            rel_low = f.rel.lower()
            cam_low = (f.camera or "").lower()
            topic_low = (f.doc_topic or "").lower()
            meta_parts = [f.category, f.subcategory]
            if f.doc_topic:
                meta_parts.append(f.doc_topic)
            if f.camera:
                meta_parts.append(f.camera)
            if f.artist:
                meta_parts.append(f.artist)
            if f.album:
                meta_parts.append(f.album)
            if f.title:
                meta_parts.append(f.title)
            if f.junk_reason:
                meta_parts.append(f.junk_reason)
            meta_low = " ".join(meta_parts).lower()

            best_ts = f.best_ts
            year = f.best_year
            idx_rows.append((
                i, name_low, rel_low, f.ext, cat_key, cat_key.lower(),
                meta_low, cam_low, topic_low, f.size, best_ts, year, f.sharpness, flags,
            ))
            if self._has_fts:
                fts_rows.append((i, name_low, rel_low, meta_low))

        con.execute("BEGIN")
        con.executemany("INSERT INTO files_idx VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)", idx_rows)
        if self._has_fts:
            con.executemany("INSERT INTO files_fts(rowid, name, rel, meta) VALUES (?,?,?,?)", fts_rows)
        con.execute("CREATE INDEX ix_size ON files_idx(size DESC)")
        con.execute("CREATE INDEX ix_cat_size ON files_idx(cat_key, size DESC)")
        con.execute("CREATE INDEX ix_year_size ON files_idx(year, size DESC)")
        con.execute("CREATE INDEX ix_ext_size ON files_idx(ext, size DESC)")
        con.execute("CREATE INDEX ix_best_ts ON files_idx(best_ts DESC)")
        con.commit()

    def update_excluded(self, paths: list[str], excluded: bool) -> None:
        ids = [self._path_to_id[p] for p in paths if p in self._path_to_id]
        if not ids:
            return
        sql = (
            f"UPDATE files_idx SET flags = flags | {FLAG_EXCLUDED} WHERE id = ?"
            if excluded else
            f"UPDATE files_idx SET flags = flags & ~{FLAG_EXCLUDED} WHERE id = ?"
        )
        self.con.executemany(sql, [(i,) for i in ids])
        self.con.commit()

    def sync_duplicates(self, dup_paths: set[str]) -> None:
        self.con.execute(f"UPDATE files_idx SET flags = flags & ~{FLAG_DUP}")
        ids = [(self._path_to_id[p],) for p in dup_paths if p in self._path_to_id]
        if ids:
            self.con.executemany(f"UPDATE files_idx SET flags = flags | {FLAG_DUP} WHERE id = ?", ids)
        self.con.commit()

    def query(
        self,
        raw_query: str = "",
        category: str = "",
        year: int = 0,
        chip: str = "all",
        sort_key: str = "size_desc",
        limit: int = 0,
    ) -> SearchOutput:
        t0 = time.perf_counter()
        pq = parse_query(raw_query)

        where: list[str] = []
        params: list = []
        used_fts = False

        # Separate trigram-eligible terms (>=3 chars) vs short terms (1-2 chars)
        # Also leverage column-scoped FTS5 pre-filtering for in:, camera:, topic: (>=3 chars)!
        fts_clauses: list[str] = []
        short_terms: list[str] = []
        if self._has_fts:
            for t in pq.pos_terms:
                if len(t) >= 3:
                    fts_clauses.append('"' + t.replace('"', '""') + '"')
                else:
                    short_terms.append(t)
            for fld in pq.in_folders:
                if len(fld) >= 3:
                    fts_clauses.append('rel:"' + fld.replace('"', '""') + '"')
            for cam in pq.cameras:
                if len(cam) >= 3:
                    fts_clauses.append('meta:"' + cam.replace('"', '""') + '"')
            for top in pq.topics:
                if len(top) >= 3:
                    fts_clauses.append('meta:"' + top.replace('"', '""') + '"')
        else:
            short_terms = list(pq.pos_terms)

        if self._has_fts and fts_clauses:
            expr = " AND ".join(fts_clauses)
            from_sql = "files_fts JOIN files_idx f ON f.id = files_fts.rowid"
            where.append("files_fts MATCH ?")
            params.append(expr)
            used_fts = True
        else:
            from_sql = "files_idx f"

        for st in short_terms:
            like = f"%{st}%"
            where.append("(f.name_low LIKE ? OR f.rel_low LIKE ? OR f.meta_low LIKE ?)")
            params.extend((like, like, like))

        for nt in pq.neg_terms:
            like = f"%{nt}%"
            where.append("(f.name_low NOT LIKE ? AND f.rel_low NOT LIKE ? AND f.meta_low NOT LIKE ?)")
            params.extend((like, like, like))

        if category:
            where.append("f.cat_key = ?")
            params.append(category)

        if pq.categories:
            clauses = []
            for c in pq.categories:
                clauses.append("f.cat_low LIKE ?")
                params.append(f"%{c}%")
            where.append("(" + " OR ".join(clauses) + ")")

        if year:
            where.append("f.year = ?")
            params.append(year)
        if pq.year_min is not None:
            where.append("f.year >= ?")
            params.append(pq.year_min)
        if pq.year_max is not None:
            where.append("f.year <= ?")
            params.append(pq.year_max)

        if pq.exts:
            placeholders = ",".join("?" for _ in pq.exts)
            where.append(f"f.ext IN ({placeholders})")
            params.extend(sorted(pq.exts))

        if pq.min_size is not None:
            where.append("f.size >= ?")
            params.append(pq.min_size)
        if pq.max_size is not None:
            where.append("f.size <= ?")
            params.append(pq.max_size)

        for fld in pq.in_folders:
            where.append("f.rel_low LIKE ?")
            params.append(f"%{fld}%")

        for cam in pq.cameras:
            where.append("f.camera_low LIKE ?")
            params.append(f"%{cam}%")

        for top in pq.topics:
            where.append("f.topic_low LIKE ?")
            params.append(f"%{top}%")

        req_flags = pq.req_flags
        if chip and chip != "all":
            cf = CHIP_TO_FLAG.get(chip)
            if cf:
                req_flags |= cf
        if req_flags:
            where.append("(f.flags & ?) = ?")
            params.extend((req_flags, req_flags))
        if pq.neg_flags:
            where.append("(f.flags & ?) = 0")
            params.append(pq.neg_flags)

        where_sql = (" WHERE " + " AND ".join(where)) if where else ""

        if sort_key == "relevance" and used_fts:
            order_sql = " ORDER BY bm25(files_fts, 6.0, 2.0, 1.0), f.size DESC"
        elif sort_key == "date_desc":
            order_sql = " ORDER BY f.best_ts DESC"
        elif sort_key == "date_asc":
            order_sql = " ORDER BY f.best_ts ASC"
        elif sort_key == "name_asc":
            order_sql = " ORDER BY f.name_low ASC"
        elif sort_key == "sharp_asc":
            order_sql = " ORDER BY (f.sharpness IS NULL) ASC, f.sharpness ASC"
        else:
            order_sql = " ORDER BY f.size DESC"

        limit_sql = f" LIMIT {int(limit)}" if limit > 0 else ""

        sql = f"SELECT f.id, f.size FROM {from_sql}{where_sql}{order_sql}{limit_sql}"
        try:
            rows = self.con.execute(sql, params).fetchall()
        except sqlite3.OperationalError:
            # Defensive fallback if unusual punctuation broke FTS5 syntax
            rows = []

        files_arr = self.files
        matched_files = [files_arr[r[0]] for r in rows]
        tot_size = sum(r[1] for r in rows)
        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        return SearchOutput(
            files=matched_files,
            total_matched=len(matched_files),
            total_size=tot_size,
            elapsed_ms=elapsed_ms,
            used_fts=used_fts,
        )

    def close(self) -> None:
        try:
            self.con.close()
        except Exception:
            pass
