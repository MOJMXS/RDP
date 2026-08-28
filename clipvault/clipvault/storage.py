"""Permanent SQLite-backed store for everything that passes through the clipboard."""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
import threading
import time
from dataclasses import dataclass
from pathlib import Path

TEXT = "text"
IMAGE = "image"
PREVIEW_CHARS = 300
SCHEMA_VERSION = 1

_SCHEMA = """
CREATE TABLE IF NOT EXISTS entries (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    kind         TEXT    NOT NULL CHECK (kind IN ('text', 'image')),
    body         TEXT    NOT NULL DEFAULT '',
    preview      TEXT    NOT NULL DEFAULT '',
    image_name   TEXT,
    thumb_name   TEXT,
    width        INTEGER,
    height       INTEGER,
    size_bytes   INTEGER NOT NULL DEFAULT 0,
    content_hash TEXT    NOT NULL UNIQUE,
    source       TEXT,
    pinned       INTEGER NOT NULL DEFAULT 0,
    copies       INTEGER NOT NULL DEFAULT 1,
    created_at   REAL    NOT NULL,
    used_at      REAL    NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_entries_order ON entries(pinned DESC, used_at DESC);
CREATE INDEX IF NOT EXISTS idx_entries_kind  ON entries(kind);
"""

_FTS_SCHEMA = """
CREATE VIRTUAL TABLE IF NOT EXISTS entries_fts USING fts5(
    body, preview, source,
    content='entries', content_rowid='id',
    tokenize="unicode61 remove_diacritics 2"
);
CREATE TRIGGER IF NOT EXISTS entries_fts_ai AFTER INSERT ON entries BEGIN
    INSERT INTO entries_fts(rowid, body, preview, source)
    VALUES (new.id, new.body, new.preview, new.source);
END;
CREATE TRIGGER IF NOT EXISTS entries_fts_ad AFTER DELETE ON entries BEGIN
    INSERT INTO entries_fts(entries_fts, rowid, body, preview, source)
    VALUES ('delete', old.id, old.body, old.preview, old.source);
END;
CREATE TRIGGER IF NOT EXISTS entries_fts_au AFTER UPDATE OF body, preview, source ON entries BEGIN
    INSERT INTO entries_fts(entries_fts, rowid, body, preview, source)
    VALUES ('delete', old.id, old.body, old.preview, old.source);
    INSERT INTO entries_fts(rowid, body, preview, source)
    VALUES (new.id, new.body, new.preview, new.source);
END;
"""


@dataclass(frozen=True)
class Entry:
    id: int
    kind: str
    body: str
    preview: str
    image_name: str | None
    thumb_name: str | None
    width: int | None
    height: int | None
    size_bytes: int
    content_hash: str
    source: str | None
    pinned: bool
    copies: int
    created_at: float
    used_at: float

    @property
    def is_image(self) -> bool:
        return self.kind == IMAGE


def make_preview(text: str, limit: int = PREVIEW_CHARS) -> str:
    """A single-line, whitespace-collapsed summary used in the list view."""
    collapsed = " ".join(text.split())
    return collapsed[:limit]


def _fts_query(query: str) -> str | None:
    """Turn free-form user input into a safe FTS5 prefix query."""
    tokens = re.findall(r"\w+", query, flags=re.UNICODE)
    if not tokens:
        return None
    return " AND ".join('"%s"*' % token.replace('"', "") for token in tokens if token)


class Store:
    """Thread-safe facade over the database and the image files beside it."""

    def __init__(self, directory: Path):
        self.dir = Path(directory)
        self.images_dir = self.dir / "images"
        self.thumbs_dir = self.dir / "thumbs"
        for path in (self.dir, self.images_dir, self.thumbs_dir):
            path.mkdir(parents=True, exist_ok=True)
        self.db_path = self.dir / "clipvault.db"
        self._lock = threading.RLock()
        self._db = sqlite3.connect(self.db_path, check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        self._db.execute("PRAGMA journal_mode=WAL")
        self._db.execute("PRAGMA synchronous=NORMAL")
        self._db.execute("PRAGMA foreign_keys=ON")
        self.fts_enabled = False
        self._migrate()

    # ------------------------------------------------------------------ setup
    def _migrate(self) -> None:
        with self._lock, self._db:
            self._db.executescript(_SCHEMA)
            try:
                self._db.executescript(_FTS_SCHEMA)
                self.fts_enabled = True
            except sqlite3.Error:
                # SQLite built without FTS5 - search falls back to LIKE.
                self.fts_enabled = False
            self._db.execute(f"PRAGMA user_version={SCHEMA_VERSION}")

    def close(self) -> None:
        with self._lock:
            self._db.close()

    # ------------------------------------------------------------------ paths
    def image_path(self, entry: Entry) -> Path | None:
        return self.images_dir / entry.image_name if entry.image_name else None

    def thumb_path(self, entry: Entry) -> Path | None:
        return self.thumbs_dir / entry.thumb_name if entry.thumb_name else None

    # ------------------------------------------------------------------ write
    def add_text(self, text: str, source: str | None = None) -> tuple[Entry, bool]:
        """Store a text snippet. Returns (entry, is_new); a repeat just moves to the top."""
        digest = hashlib.sha256(b"t:" + text.encode("utf-8")).hexdigest()
        existing = self._bump(digest)
        if existing is not None:
            return existing, False
        now = time.time()
        with self._lock, self._db:
            cursor = self._db.execute(
                """INSERT INTO entries
                   (kind, body, preview, size_bytes, content_hash, source, created_at, used_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (TEXT, text, make_preview(text), len(text.encode("utf-8")),
                 digest, source, now, now),
            )
            entry_id = cursor.lastrowid
        return self.get(entry_id), True   # type: ignore[return-value]

    def add_image(
        self,
        png_bytes: bytes,
        width: int,
        height: int,
        thumb_bytes: bytes | None = None,
        source: str | None = None,
    ) -> tuple[Entry, bool]:
        """Store an image; the PNG lands next to the database, the row points at it."""
        digest = hashlib.sha256(b"i:" + png_bytes).hexdigest()
        existing = self._bump(digest)
        if existing is not None:
            return existing, False

        image_name = f"{digest}.png"
        (self.images_dir / image_name).write_bytes(png_bytes)
        thumb_name = None
        if thumb_bytes:
            thumb_name = f"{digest}.png"
            (self.thumbs_dir / thumb_name).write_bytes(thumb_bytes)

        now = time.time()
        with self._lock, self._db:
            cursor = self._db.execute(
                """INSERT INTO entries
                   (kind, body, preview, image_name, thumb_name, width, height,
                    size_bytes, content_hash, source, created_at, used_at)
                   VALUES (?, '', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (IMAGE, f"{width}x{height}", image_name, thumb_name, width, height,
                 len(png_bytes), digest, source, now, now),
            )
            entry_id = cursor.lastrowid
        return self.get(entry_id), True   # type: ignore[return-value]

    def _bump(self, digest: str) -> Entry | None:
        """If the content is already stored, refresh its position instead of duplicating."""
        with self._lock, self._db:
            row = self._db.execute(
                "SELECT id FROM entries WHERE content_hash = ?", (digest,)
            ).fetchone()
            if row is None:
                return None
            self._db.execute(
                "UPDATE entries SET used_at = ?, copies = copies + 1 WHERE id = ?",
                (time.time(), row["id"]),
            )
        return self.get(row["id"])

    def touch(self, entry_id: int) -> None:
        """Mark an entry as used again (called when the user copies it back)."""
        with self._lock, self._db:
            self._db.execute(
                "UPDATE entries SET used_at = ?, copies = copies + 1 WHERE id = ?",
                (time.time(), entry_id),
            )

    def set_pinned(self, entry_id: int, pinned: bool) -> None:
        with self._lock, self._db:
            self._db.execute(
                "UPDATE entries SET pinned = ? WHERE id = ?", (1 if pinned else 0, entry_id)
            )

    def delete(self, entry_id: int) -> bool:
        entry = self.get(entry_id)
        if entry is None:
            return False
        with self._lock, self._db:
            self._db.execute("DELETE FROM entries WHERE id = ?", (entry_id,))
        self._drop_files(entry)
        return True

    def clear(self, keep_pinned: bool = True) -> int:
        """Wipe the history. Pinned entries survive unless asked otherwise."""
        where = "WHERE pinned = 0" if keep_pinned else ""
        with self._lock, self._db:
            doomed = [self._row_to_entry(r)
                      for r in self._db.execute(f"SELECT * FROM entries {where}")]
            self._db.execute(f"DELETE FROM entries {where}")
        for entry in doomed:
            self._drop_files(entry)
        return len(doomed)

    def _drop_files(self, entry: Entry) -> None:
        """Remove image files that no surviving row references."""
        for path in (self.image_path(entry), self.thumb_path(entry)):
            if path is None or not path.exists():
                continue
            with self._lock:
                still_used = self._db.execute(
                    "SELECT 1 FROM entries WHERE content_hash = ? LIMIT 1", (entry.content_hash,)
                ).fetchone()
            if still_used:
                continue
            try:
                path.unlink()
            except OSError:
                pass

    def prune(self, max_entries: int = 0, retention_days: int = 0) -> int:
        """Enforce the retention settings. Pinned entries are never pruned."""
        removed: list[Entry] = []
        with self._lock, self._db:
            if retention_days > 0:
                cutoff = time.time() - retention_days * 86400
                removed += [self._row_to_entry(r) for r in self._db.execute(
                    "SELECT * FROM entries WHERE pinned = 0 AND used_at < ?", (cutoff,))]
                self._db.execute(
                    "DELETE FROM entries WHERE pinned = 0 AND used_at < ?", (cutoff,))
            if max_entries > 0:
                rows = self._db.execute(
                    """SELECT * FROM entries WHERE pinned = 0
                       ORDER BY used_at DESC LIMIT -1 OFFSET ?""", (max_entries,)).fetchall()
                if rows:
                    removed += [self._row_to_entry(r) for r in rows]
                    self._db.executemany(
                        "DELETE FROM entries WHERE id = ?", [(r["id"],) for r in rows])
        for entry in removed:
            self._drop_files(entry)
        return len(removed)

    # ------------------------------------------------------------------- read
    def get(self, entry_id: int) -> Entry | None:
        with self._lock:
            row = self._db.execute("SELECT * FROM entries WHERE id = ?", (entry_id,)).fetchone()
        return self._row_to_entry(row) if row else None

    def search(
        self,
        query: str = "",
        kind: str | None = None,
        pinned_only: bool = False,
        limit: int = 200,
        offset: int = 0,
    ) -> list[Entry]:
        """Newest first, pinned entries always on top."""
        clauses: list[str] = []
        params: list = []
        sql = "SELECT e.* FROM entries e"

        match = _fts_query(query) if (query.strip() and self.fts_enabled) else None
        if match:
            sql += " JOIN entries_fts f ON f.rowid = e.id"
            clauses.append("entries_fts MATCH ?")
            params.append(match)
        elif query.strip():
            like = f"%{query.strip()}%"
            clauses.append("(e.body LIKE ? OR e.preview LIKE ? OR IFNULL(e.source,'') LIKE ?)")
            params += [like, like, like]

        if kind in (TEXT, IMAGE):
            clauses.append("e.kind = ?")
            params.append(kind)
        if pinned_only:
            clauses.append("e.pinned = 1")

        if clauses:
            sql += " WHERE " + " AND ".join(clauses)
        sql += " ORDER BY e.pinned DESC, e.used_at DESC LIMIT ? OFFSET ?"
        params += [limit, offset]

        with self._lock:
            try:
                rows = self._db.execute(sql, params).fetchall()
            except sqlite3.OperationalError:
                # A malformed FTS expression must never break the UI.
                return []
        return [self._row_to_entry(row) for row in rows]

    def stats(self) -> dict:
        with self._lock:
            row = self._db.execute(
                """SELECT COUNT(*) AS total,
                          SUM(kind = 'text')  AS texts,
                          SUM(kind = 'image') AS images,
                          SUM(pinned)         AS pinned,
                          MIN(created_at)     AS oldest
                   FROM entries"""
            ).fetchone()
        db_bytes = self.db_path.stat().st_size if self.db_path.exists() else 0
        image_bytes = sum(p.stat().st_size for p in self.images_dir.glob("*.png"))
        return {
            "total": row["total"] or 0,
            "texts": row["texts"] or 0,
            "images": row["images"] or 0,
            "pinned": row["pinned"] or 0,
            "oldest": row["oldest"],
            "db_bytes": db_bytes,
            "image_bytes": image_bytes,
        }

    def export_json(self, path: Path) -> int:
        """Plain-text dump of the history (image rows keep their file names)."""
        entries = self.search(limit=10_000_000)
        payload = [
            {
                "id": e.id, "kind": e.kind, "text": e.body, "preview": e.preview,
                "image": e.image_name, "width": e.width, "height": e.height,
                "source": e.source, "pinned": e.pinned, "copies": e.copies,
                "created_at": e.created_at, "used_at": e.used_at,
            }
            for e in entries
        ]
        Path(path).write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
        return len(payload)

    @staticmethod
    def _row_to_entry(row: sqlite3.Row) -> Entry:
        return Entry(
            id=row["id"], kind=row["kind"], body=row["body"], preview=row["preview"],
            image_name=row["image_name"], thumb_name=row["thumb_name"],
            width=row["width"], height=row["height"], size_bytes=row["size_bytes"],
            content_hash=row["content_hash"], source=row["source"],
            pinned=bool(row["pinned"]), copies=row["copies"],
            created_at=row["created_at"], used_at=row["used_at"],
        )
