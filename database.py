"""SQLite3 persistence layer for Wordpocket.

All database access lives here; the UI never issues SQL directly. A short-lived
connection is kept per thread (via :mod:`threading.local`) so background workers
can safely write to the translation cache while the UI reads.
"""

from __future__ import annotations

import json
import os
import sqlite3
import threading
from datetime import datetime, timedelta, timezone

import srs
from srs import (
    ALL_STATUSES,
    STATUS_IGNORED,
    STATUS_LEARNING,
    STATUS_MASTERED,
    STATUS_NEW,
    STATUS_REVIEWING,
    STATUS_TO_LEARN,
)

# Origins for stored meanings.
ORIGIN_AUTO = "auto"
ORIGIN_USER = "user"


def utcnow() -> str:
    """Return the current UTC time as an ISO-8601 string."""
    return datetime.now(timezone.utc).isoformat()


def local_day_bounds(day=None) -> tuple[str, str]:
    """UTC instants bounding a local calendar day, including DST changes."""
    day = day or datetime.now().date()
    start = datetime.combine(day, datetime.min.time()).astimezone()
    end = datetime.combine(day + timedelta(days=1), datetime.min.time()).astimezone()
    return start.astimezone(timezone.utc).isoformat(), end.astimezone(timezone.utc).isoformat()


def today_cutoff() -> str:
    return (datetime.fromisoformat(local_day_bounds()[1]) - timedelta(milliseconds=1)).isoformat()


def normalize(text: str) -> str:
    """Normalise a word/meaning for duplicate detection."""
    return " ".join(str(text).strip().split()).casefold()


class Database:
    """Thin, explicit SQLite3 repository."""

    def __init__(self, path: str) -> None:
        self.path = path
        self._local = threading.local()
        self._write_lock = threading.RLock()
        self._conn().executescript(_SCHEMA)
        self._conn().commit()
        self._ensure_word_columns()
        self._migrate_review_activity()
        self._migrate_added_days()
        self._migrate_srs_progress()

    def _migrate_srs_progress(self) -> None:
        """Backfill ``srs_progress`` and canonicalise statuses once.

        The old ``progress`` table (due_at/interval_days/ease/reps/lapses) is
        carried over into the SM-2 ``srs_progress`` layout, statuses move to the
        canonical ladder names, and the legacy table is renamed to keep the old
        rows as a backup. Existing user data is never deleted.
        """
        if self._meta_get("srs_progress_v1") == "1":
            return
        conn = self._conn()
        with self._write_lock, conn:
            conn.execute(
                "INSERT OR IGNORE INTO srs_progress "
                "(word_id, ease_factor, interval_days, next_review, last_reviewed, "
                "review_count, correct_count, updated_at) "
                "SELECT word_id, ease, "
                "CAST(MAX(1, CAST(interval_days AS INTEGER)) AS INTEGER), due_at, "
                "last_review_at, MAX(reps, 0), 0, CURRENT_TIMESTAMP "
                "FROM progress")
            conn.execute(
                "UPDATE words SET status = CASE lower(status) "
                "WHEN 'new' THEN ? WHEN 'to learn' THEN ? WHEN 'reviewing' THEN ? "
                "WHEN 'learning' THEN ? WHEN 'mastered' THEN ? WHEN 'ignored' THEN ? "
                "ELSE status END",
                (STATUS_NEW, STATUS_TO_LEARN, STATUS_REVIEWING,
                 STATUS_LEARNING, STATUS_MASTERED, STATUS_IGNORED))
            tables = {row["name"] for row in
                      conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if "progress" in tables and "progress_legacy" not in tables:
                conn.execute("ALTER TABLE progress RENAME TO progress_legacy")
            conn.execute("INSERT OR REPLACE INTO schema_meta(key,value) "
                         "VALUES('srs_progress_v1','1')")

    def _ensure_word_columns(self) -> None:
        """Add fields introduced after the first SQLite schema without losing rows."""
        columns = {row["name"] for row in self._conn().execute("PRAGMA table_info(words)")}
        if "favorite" not in columns:
            self._execute("ALTER TABLE words ADD COLUMN favorite INTEGER NOT NULL DEFAULT 0")

    def _migrate_added_days(self) -> None:
        if self._meta_get("added_days_v1") == "1":
            return
        conn = self._conn()
        with self._write_lock, conn:
            conn.execute("INSERT OR IGNORE INTO added_days(day) "
                         "SELECT DISTINCT date(created_at,'localtime') FROM words "
                         "WHERE date(created_at,'localtime') IS NOT NULL")
            conn.execute("INSERT OR REPLACE INTO schema_meta(key,value) VALUES('added_days_v1','1')")

    def _migrate_review_activity(self) -> None:
        if self._meta_get("review_activity_v1") == "1":
            return
        conn = self._conn()
        with self._write_lock, conn:
            conn.execute("INSERT OR IGNORE INTO progress(word_id, due_at) "
                         "SELECT id, created_at FROM words")
            days = conn.execute(
                "SELECT DISTINCT date(reviewed_at, 'localtime') AS day FROM reviews"
            ).fetchall()
            from datetime import date
            for row in days:
                if not row["day"]:
                    continue
                day = date.fromisoformat(row["day"])
                _, end = local_day_bounds(day)
                pending = conn.execute(
                    "SELECT 1 FROM words w WHERE julianday(w.created_at) < julianday(?) "
                    "AND julianday(COALESCE((SELECT r.new_due FROM reviews r "
                    "WHERE r.word_id=w.id AND julianday(r.reviewed_at)<julianday(?) "
                    "ORDER BY julianday(r.reviewed_at) DESC, r.id DESC LIMIT 1), "
                    "w.created_at)) < julianday(?) LIMIT 1", (end, end, end)
                ).fetchone()
                if not pending:
                    conn.execute("INSERT OR IGNORE INTO completed_days(day) VALUES(?)", (row["day"],))
            conn.execute("INSERT OR REPLACE INTO schema_meta(key,value) VALUES('review_activity_v1','1')")

    # ------------------------------------------------------------------ #
    # Connection handling
    # ------------------------------------------------------------------ #

    def _conn(self) -> sqlite3.Connection:
        conn = getattr(self._local, "conn", None)
        if conn is None:
            conn = sqlite3.connect(self.path, check_same_thread=False)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA foreign_keys = ON")
            conn.execute("PRAGMA journal_mode = WAL")
            self._local.conn = conn
        return conn

    def close(self) -> None:
        conn = getattr(self._local, "conn", None)
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass
            self._local.conn = None

    def _execute(self, sql: str, params: tuple = ()) -> sqlite3.Cursor:
        with self._write_lock:
            cur = self._conn().execute(sql, params)
            self._conn().commit()
            return cur

    # ------------------------------------------------------------------ #
    # Schema metadata / migrations
    # ------------------------------------------------------------------ #

    def _meta_get(self, key: str) -> str | None:
        row = self._conn().execute(
            "SELECT value FROM schema_meta WHERE key = ?", (key,)
        ).fetchone()
        return row["value"] if row else None

    def _meta_set(self, key: str, value: str) -> None:
        self._execute(
            "INSERT INTO schema_meta(key, value) VALUES(?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, value),
        )

    def migrate_legacy(self, path_manager) -> None:
        """Import data from the previous JSON-based format, exactly once.

        Existing vocabulary, settings and user data are preserved; nothing is
        deleted. The legacy files are left untouched as a backup.
        """
        if self._meta_get("legacy_migrated") == "1":
            return

        try:
            self._migrate_settings(path_manager)
            self._migrate_dictionaries(path_manager)
        except Exception as exc:  # pragma: no cover - defensive
            print(f"[DB] Legacy migration failed: {exc}")
            return

        self._meta_set("legacy_migrated", "1")

    def _migrate_settings(self, path_manager) -> None:
        settings_file = path_manager.settings_file_path
        if not os.path.exists(settings_file):
            return
        try:
            with open(settings_file, "r", encoding="utf-8") as handle:
                data = json.load(handle)
        except Exception:
            return
        existing = self.all_settings()
        for key, value in data.items():
            if key not in existing:
                self.set_setting(key, value)

    def _migrate_dictionaries(self, path_manager) -> None:
        data_dir = path_manager.data_dir
        if not os.path.isdir(data_dir):
            return
        for filename in os.listdir(data_dir):
            if not (filename.startswith("dict_") and filename.endswith(".json")):
                continue
            stem = filename[len("dict_"): -len(".json")]
            if "_" not in stem:
                continue
            source, target = stem.split("_", 1)
            try:
                with open(os.path.join(data_dir, filename), "r", encoding="utf-8") as handle:
                    entries = json.load(handle)
            except Exception:
                continue
            for entry in entries or []:
                word = str(entry.get("word", "")).strip()
                meaning = str(entry.get("meaning", "")).strip()
                if not word:
                    continue
                self.save_word(word, source, target, [meaning] if meaning else [],
                               origin=ORIGIN_USER)

    # ------------------------------------------------------------------ #
    # Settings
    # ------------------------------------------------------------------ #

    def get_setting(self, key: str, default=None):
        row = self._conn().execute(
            "SELECT value FROM settings WHERE key = ?", (key,)
        ).fetchone()
        if row is None:
            return default
        try:
            return json.loads(row["value"])
        except Exception:
            return row["value"]

    def set_setting(self, key: str, value) -> None:
        self._execute(
            "INSERT INTO settings(key, value) VALUES(?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, json.dumps(value, ensure_ascii=False)),
        )

    def all_settings(self) -> dict:
        rows = self._conn().execute("SELECT key, value FROM settings").fetchall()
        result = {}
        for row in rows:
            try:
                result[row["key"]] = json.loads(row["value"])
            except Exception:
                result[row["key"]] = row["value"]
        return result

    # ------------------------------------------------------------------ #
    # Words & meanings
    # ------------------------------------------------------------------ #

    def get_word_by_text(self, text: str, source: str, target: str) -> dict | None:
        row = self._conn().execute(
            "SELECT * FROM words WHERE normalized = ? AND source_lang = ? AND target_lang = ?",
            (normalize(text), source, target),
        ).fetchone()
        return self._word_dict(row) if row else None

    def get_word(self, word_id: int) -> dict | None:
        row = self._conn().execute(
            "SELECT * FROM words WHERE id = ?", (word_id,)
        ).fetchone()
        return self._word_dict(row) if row else None

    def save_word(self, text: str, source: str, target: str,
                  meanings: list[str], origin: str = ORIGIN_AUTO,
                  status: str | None = None) -> tuple[int, bool]:
        """Insert a new word or extend an existing one.

        Existing meanings are never overwritten. Returns ``(word_id, created)``.
        """
        text = str(text).strip()
        existing = self.get_word_by_text(text, source, target)
        if existing:
            self._merge_meanings(existing["id"], meanings, origin)
            return existing["id"], False

        now = utcnow()
        cur = self._execute(
            "INSERT INTO words(text, normalized, source_lang, target_lang, status, created_at, updated_at) "
            "VALUES(?, ?, ?, ?, ?, ?, ?)",
            (text, normalize(text), source, target, status or STATUS_NEW, now, now),
        )
        word_id = cur.lastrowid
        self._execute("INSERT OR IGNORE INTO added_days(day) VALUES(?)",
                      (datetime.fromisoformat(now).astimezone().date().isoformat(),))
        self._merge_meanings(word_id, meanings, origin)
        self._ensure_srs(word_id)
        return word_id, True

    def update_word(self, word_id: int, text: str | None = None,
                    status: str | None = None, favorite: bool | None = None) -> None:
        fields, params = [], []
        if text is not None:
            fields.append("text = ?")
            params.append(str(text).strip())
            fields.append("normalized = ?")
            params.append(normalize(text))
        if status is not None:
            fields.append("status = ?")
            params.append(status)
        if favorite is not None:
            fields.append("favorite = ?")
            params.append(int(bool(favorite)))
        fields.append("updated_at = ?")
        params.append(utcnow())
        params.append(word_id)
        self._execute(f"UPDATE words SET {', '.join(fields)} WHERE id = ?", tuple(params))

    def delete_word(self, word_id: int) -> None:
        self._execute("DELETE FROM words WHERE id = ?", (word_id,))

    def set_words_favorite(self, word_ids: list[int], favorite: bool) -> int:
        ids = list(dict.fromkeys(int(word_id) for word_id in word_ids))
        if not ids:
            return 0
        placeholders = ",".join("?" for _ in ids)
        with self._write_lock, self._conn() as conn:
            cursor = conn.execute(
                f"UPDATE words SET favorite=?, updated_at=? WHERE id IN ({placeholders})",
                (int(bool(favorite)), utcnow(), *ids))
            return cursor.rowcount

    def set_meaning_origin_user(self, meaning_id: int) -> None:
        self._execute("UPDATE meanings SET origin = ? WHERE id = ?", (ORIGIN_USER, meaning_id))

    def add_meaning(self, word_id: int, text: str, origin: str = ORIGIN_USER) -> int | None:
        text = str(text).strip()
        if not text:
            return None
        key = normalize(text)
        position = 0
        for meaning in self.get_meanings(word_id):
            if normalize(meaning["text"]) == key:
                return meaning["id"]
            position += 1
        cur = self._execute(
            "INSERT INTO meanings(word_id, text, origin, position, created_at) "
            "VALUES(?, ?, ?, ?, ?)",
            (word_id, text, origin, position, utcnow()),
        )
        self._touch_word(word_id)
        return cur.lastrowid

    def delete_meaning(self, meaning_id: int) -> None:
        row = self._conn().execute(
            "SELECT word_id FROM meanings WHERE id = ?", (meaning_id,)
        ).fetchone()
        self._execute("DELETE FROM meanings WHERE id = ?", (meaning_id,))
        if row:
            self._touch_word(row["word_id"])

    def get_meanings(self, word_id: int) -> list[dict]:
        rows = self._conn().execute(
            "SELECT id, text, origin, position FROM meanings "
            "WHERE word_id = ? ORDER BY position, id",
            (word_id,),
        ).fetchall()
        return [dict(row) for row in rows]

    def _merge_meanings(self, word_id: int, meanings: list[str], origin: str) -> None:
        existing = {normalize(m["text"]) for m in self.get_meanings(word_id)}
        position = len(existing)
        for meaning in meanings:
            value = str(meaning).strip()
            if not value or normalize(value) in existing:
                continue
            self._execute(
                "INSERT INTO meanings(word_id, text, origin, position, created_at) "
                "VALUES(?, ?, ?, ?, ?)",
                (word_id, value, origin, position, utcnow()),
            )
            existing.add(normalize(value))
            position += 1

    def _touch_word(self, word_id: int) -> None:
        self._execute("UPDATE words SET updated_at = ? WHERE id = ?", (utcnow(), word_id))

    def _word_dict(self, row: sqlite3.Row) -> dict:
        word = dict(row)
        word["meanings"] = self.get_meanings(word["id"])
        details = self._conn().execute(
            "SELECT definition, examples FROM word_details WHERE word_id=?", (word["id"],)
        ).fetchone()
        word["definition"] = details["definition"] if details else ""
        word["examples"] = json.loads(details["examples"]) if details else []
        progress = self.get_progress(word["id"])
        word.update(progress)
        return word

    def save_details(self, word_id: int, definition: str = "", examples=()) -> None:
        examples = [str(item).strip() for item in examples if str(item).strip()][:2]
        self._execute(
            "INSERT INTO word_details(word_id, definition, examples) VALUES(?, ?, ?) "
            "ON CONFLICT(word_id) DO UPDATE SET definition=excluded.definition, examples=excluded.examples",
            (word_id, str(definition).strip(), json.dumps(examples, ensure_ascii=False)),
        )
        self._touch_word(word_id)

    def list_words(self, source: str, target: str, search: str | None = None,
                   status: str | None = None, sort: str = "added_desc",
                   favorites_only: bool = False) -> list[dict]:
        query = "SELECT * FROM words WHERE source_lang = ? AND target_lang = ?"
        params: list = [source, target]
        if status:
            query += " AND status = ?"
            params.append(status)
        if favorites_only:
            query += " AND favorite = 1"
        if search:
            query += (" AND (text LIKE ? OR id IN "
                      "(SELECT word_id FROM meanings WHERE text LIKE ?) OR id IN "
                      "(SELECT word_id FROM word_details "
                      "WHERE definition LIKE ? OR examples LIKE ?))")
            like = f"%{search}%"
            params.extend([like, like, like, like])

        order = {
            "added_desc": "created_at DESC",
            "added_asc": "created_at ASC",
            "alpha_asc": "text COLLATE NOCASE ASC",
            "alpha_desc": "text COLLATE NOCASE DESC",
        }.get(sort, "created_at DESC")
        query += f" ORDER BY {order}"

        rows = self._conn().execute(query, tuple(params)).fetchall()
        return [self._word_dict(row) for row in rows]

    def count_words(self, source: str, target: str) -> int:
        row = self._conn().execute(
            "SELECT COUNT(*) AS c FROM words WHERE source_lang = ? AND target_lang = ?",
            (source, target),
        ).fetchone()
        return row["c"]

    def language_pairs(self) -> list[tuple[str, str]]:
        rows = self._conn().execute(
            "SELECT DISTINCT source_lang, target_lang FROM words "
            "ORDER BY source_lang, target_lang"
        ).fetchall()
        return [(row["source_lang"], row["target_lang"]) for row in rows]

    # ------------------------------------------------------------------ #
    # Learning progress
    # ------------------------------------------------------------------ #

    def _ensure_srs(self, word_id: int) -> None:
        self._execute(
            "INSERT OR IGNORE INTO srs_progress(word_id) VALUES(?)", (word_id,))

    def get_progress(self, word_id: int) -> dict:
        row = self._conn().execute(
            "SELECT ease_factor, interval_days, next_review, last_reviewed, "
            "review_count, correct_count FROM srs_progress WHERE word_id = ?",
            (word_id,),
        ).fetchone()
        return dict(row) if row else {
            "ease_factor": 2.5, "interval_days": 0, "next_review": None,
            "last_reviewed": None, "review_count": 0, "correct_count": 0,
        }

    def get_cards_progress(self, word_ids: list[int]) -> dict:
        """SM-2 scheduling rows for several words as ``{word_id: row_dict}``."""
        ids = [int(word_id) for word_id in word_ids]
        if not ids:
            return {}
        rows = {}
        for start in range(0, len(ids), 500):
            chunk = ids[start:start + 500]
            marks = ",".join("?" for _ in chunk)
            for row in self._conn().execute(
                    f"SELECT * FROM srs_progress WHERE word_id IN ({marks})", chunk):
                rows[row["word_id"]] = dict(row)
        return rows

    def update_progress(self, word_id: int, **fields) -> None:
        allowed = {"ease_factor", "interval_days", "next_review",
                   "last_reviewed", "review_count", "correct_count"}
        sets = {k: v for k, v in fields.items() if k in allowed}
        if not sets:
            return
        columns = ", ".join(f"{k} = ?" for k in sets)
        params = list(sets.values()) + [word_id]
        self._execute(f"UPDATE srs_progress SET {columns} WHERE word_id = ?", tuple(params))

    def review_queue(self, source: str | None, target: str | None, now: str,
                     limit: int | None = None, new_limit: int | None = None) -> list[dict]:
        """Words due for flashcard review, most overdue first, new words last.

        A ``source``/``target`` pair restricts the queue to that language
        combination; passing ``None`` for both draws from every pair (the
        dashboard's daily review). ``Ignored`` words are excluded — the user
        opted them out of studying. ``new_limit`` caps how many never-graded
        words are included.
        """
        query = ("SELECT w.* FROM words w LEFT JOIN srs_progress s ON s.word_id = w.id "
                 "WHERE lower(trim(COALESCE(w.status, ''))) != 'ignored'")
        params: list = []
        if source is not None and target is not None:
            query += " AND w.source_lang = ? AND w.target_lang = ?"
            params.extend((source, target))
        query += (" AND (COALESCE(s.review_count, 0) = 0 OR s.next_review IS NULL "
                  "OR julianday(s.next_review) <= julianday(?)) "
                  "ORDER BY (COALESCE(s.review_count, 0) = 0) ASC, "
                  "COALESCE(s.review_count, 0) ASC, s.next_review ASC, "
                  "w.created_at ASC, w.id ASC")
        params.append(now)
        if limit:
            query += " LIMIT ?"
            params.append(limit)
        rows = self._conn().execute(query, tuple(params)).fetchall()
        words = [self._word_dict(row) for row in rows]
        if new_limit is not None:
            kept, new_seen = [], 0
            for word in words:
                if word.get("review_count"):
                    kept.append(word)
                elif new_seen < new_limit:
                    kept.append(word)
                    new_seen += 1
            words = kept
        return words

    def due_review_count(self, source: str | None, target: str | None, now: str) -> int:
        query = ("SELECT COUNT(*) AS c FROM words w "
                 "LEFT JOIN srs_progress s ON s.word_id = w.id WHERE 1=1")
        params: list = []
        if source is not None and target is not None:
            query += " AND w.source_lang = ? AND w.target_lang = ?"
            params.extend((source, target))
        query += (" AND lower(trim(COALESCE(w.status, ''))) != 'ignored' "
                  "AND COALESCE(s.review_count, 0) > 0 "
                  "AND (s.next_review IS NULL OR julianday(s.next_review) <= julianday(?))")
        params.append(now)
        return self._conn().execute(query, tuple(params)).fetchone()["c"]

    def candidate_count(self, source: str, target: str) -> int:
        """Studiable words in the pair that are due or never graded."""
        row = self._conn().execute(
            "SELECT COUNT(*) AS c FROM words w LEFT JOIN srs_progress s ON s.word_id = w.id "
            "WHERE w.source_lang = ? AND w.target_lang = ? "
            "AND lower(trim(COALESCE(w.status, ''))) != 'ignored' "
            "AND COALESCE(s.review_count, 0) = 0",
            (source, target),
        ).fetchone()
        return row["c"]

    def record_grade(self, word_id: int, state: dict, status: str, reviewed_at: str,
                     grade: str | None = None, touch_reviewed: bool = True) -> None:
        """Persist a card's SM-2 schedule, its status and the review event.

        ``state`` is the dict from :mod:`srs` (apply_grade / regrade / lapse).
        ``grade`` is the easy/good/hard the user picked, logged to ``reviews``
        so the dashboard can count reviews and accuracy. ``touch_reviewed`` is
        False for a lapse, which reschedules a word without it having been
        answered.
        """
        conn = self._conn()
        with self._write_lock, conn:
            before = conn.execute(
                "SELECT next_review FROM srs_progress WHERE word_id = ?", (word_id,)
            ).fetchone()
            conn.execute(
                "INSERT INTO srs_progress(word_id, ease_factor, interval_days, next_review, "
                "last_reviewed, review_count, correct_count, updated_at) "
                "VALUES(?, ?, ?, ?, ?, ?, ?, ?) "
                "ON CONFLICT(word_id) DO UPDATE SET "
                "ease_factor = excluded.ease_factor, interval_days = excluded.interval_days, "
                "next_review = excluded.next_review, "
                "last_reviewed = CASE WHEN ? THEN excluded.last_reviewed "
                "ELSE srs_progress.last_reviewed END, "
                "review_count = excluded.review_count, correct_count = excluded.correct_count, "
                "updated_at = excluded.updated_at",
                (word_id, state["ease_factor"], state["interval_days"], state["next_review"],
                 reviewed_at if touch_reviewed else None, state["review_count"],
                 state["correct_count"], reviewed_at, 1 if touch_reviewed else 0))
            conn.execute("UPDATE words SET status=?, updated_at=? WHERE id=?",
                         (status, reviewed_at, word_id))
            if touch_reviewed:
                conn.execute(
                    "INSERT INTO reviews(word_id, reviewed_at, rating, previous_due, new_due, "
                    "interval_days, ease, reps) VALUES(?, ?, ?, ?, ?, ?, ?, ?)",
                    (word_id, reviewed_at, grade or "",
                     before["next_review"] if before else None, state["next_review"],
                     state["interval_days"], state["ease_factor"], state["review_count"]))
            pending = conn.execute(
                "SELECT 1 FROM words w LEFT JOIN srs_progress s ON s.word_id = w.id "
                "WHERE lower(trim(COALESCE(w.status, ''))) != 'ignored' "
                "AND (COALESCE(s.review_count, 0) = 0 OR s.next_review IS NULL "
                "OR julianday(s.next_review) < julianday(?)) LIMIT 1",
                (local_day_bounds()[1],)).fetchone()
            if not pending:
                day = datetime.fromisoformat(reviewed_at).astimezone().date().isoformat()
                conn.execute("INSERT OR IGNORE INTO completed_days(day) VALUES(?)", (day,))

    def dashboard_stats(self, start: str | None, end: str, today_start: str,
                        today_end: str, now: str) -> dict:
        conn = self._conn()
        def count(sql, args=()):
            return conn.execute(sql, args).fetchone()[0]
        total = count("SELECT COUNT(*) FROM words")
        added = count("SELECT COUNT(*) FROM words WHERE julianday(created_at)<julianday(?) "
                      "AND (? IS NULL OR julianday(created_at)>=julianday(?))", (end, start, start))
        reviews = count("SELECT COUNT(*) FROM reviews WHERE julianday(reviewed_at)<julianday(?) "
                        "AND (? IS NULL OR julianday(reviewed_at)>=julianday(?))", (end, start, start))
        successful = count("SELECT COUNT(*) FROM reviews WHERE rating IN ('easy','good') "
                           "AND julianday(reviewed_at)<julianday(?) "
                           "AND (? IS NULL OR julianday(reviewed_at)>=julianday(?))", (end, start, start))
        due = count("SELECT COUNT(*) FROM words w LEFT JOIN srs_progress s ON s.word_id=w.id "
                    "WHERE lower(trim(COALESCE(w.status, ''))) != 'ignored' "
                    "AND (COALESCE(s.review_count, 0) = 0 OR s.next_review IS NULL "
                    "OR julianday(s.next_review)<julianday(?))",
                    (today_end,))
        ready = count("SELECT COUNT(*) FROM words w LEFT JOIN srs_progress s ON s.word_id=w.id "
                      "WHERE lower(trim(COALESCE(w.status, ''))) != 'ignored' "
                      "AND (COALESCE(s.review_count, 0) = 0 OR s.next_review IS NULL "
                      "OR julianday(s.next_review)<=julianday(?))",
                      (now,))
        done = count("SELECT COUNT(DISTINCT r.word_id) FROM reviews r "
                     "JOIN srs_progress p ON p.word_id=r.word_id "
                     "WHERE julianday(r.reviewed_at)>=julianday(?) AND julianday(r.reviewed_at)<julianday(?) "
                     "AND julianday(p.next_review)>=julianday(?)", (today_start, today_end, today_end))
        active = {r[0] for r in conn.execute(
            "SELECT day FROM added_days UNION SELECT day FROM completed_days")}
        day = datetime.fromisoformat(now).astimezone().date()
        if day.isoformat() not in active:
            day -= timedelta(days=1)
        streak = 0
        while day.isoformat() in active:
            streak += 1
            day -= timedelta(days=1)
        return dict(total=total, added=added, reviews=reviews, due=due, ready=ready, done=done,
                    streak=streak, accuracy=100 * successful / reviews if reviews else None)

    # ------------------------------------------------------------------ #
    # Review history
    # ------------------------------------------------------------------ #

    def add_review(self, word_id: int, rating: str, previous_due: str | None,
                   new_due: str, interval_days: float, ease: float, reps: int,
                   reviewed_at: str | None = None) -> None:
        self._execute(
            "INSERT INTO reviews(word_id, reviewed_at, rating, previous_due, new_due, "
            "interval_days, ease, reps) VALUES(?, ?, ?, ?, ?, ?, ?, ?)",
            (word_id, reviewed_at or utcnow(), rating, previous_due, new_due,
             interval_days, ease, reps),
        )

    def list_reviews(self, word_id: int) -> list[dict]:
        rows = self._conn().execute(
            "SELECT * FROM reviews WHERE word_id = ? ORDER BY reviewed_at DESC",
            (word_id,),
        ).fetchall()
        return [dict(row) for row in rows]

    def review_count(self, source: str, target: str) -> int:
        row = self._conn().execute(
            "SELECT COUNT(*) AS c FROM reviews r JOIN words w ON w.id = r.word_id "
            "WHERE w.source_lang = ? AND w.target_lang = ?",
            (source, target),
        ).fetchone()
        return row["c"]

    def stats(self, source: str, target: str, now: str) -> dict:
        total = self.count_words(source, target)
        due = self.due_review_count(source, target, now) + self.candidate_count(source, target)
        rows = self._conn().execute(
            "SELECT status, COUNT(*) AS c FROM words "
            "WHERE source_lang = ? AND target_lang = ? GROUP BY status",
            (source, target),
        ).fetchall()
        by_status = {row["status"]: row["c"] for row in rows}
        reviews = self.review_count(source, target)
        good = self._conn().execute(
            "SELECT COUNT(*) AS c FROM reviews r JOIN words w ON w.id = r.word_id "
            "WHERE w.source_lang = ? AND w.target_lang = ? "
            "AND r.rating IN ('easy', 'good')",
            (source, target),
        ).fetchone()["c"]
        accuracy = (good / reviews * 100) if reviews else 0.0
        return {
            "total": total,
            "due": due,
            "reviews": reviews,
            "accuracy": accuracy,
            "mastered": by_status.get(STATUS_MASTERED, 0),
            "learning": by_status.get(STATUS_LEARNING, 0) + by_status.get(STATUS_TO_LEARN, 0),
            "review": by_status.get(STATUS_REVIEWING, 0),
        }

    # ------------------------------------------------------------------ #
    # Translation cache
    # ------------------------------------------------------------------ #

    def get_cached(self, source: str, target: str, source_key: str) -> dict | None:
        row = self._conn().execute(
            "SELECT source_text, translation, alternatives, provider FROM translation_cache "
            "WHERE source_lang = ? AND target_lang = ? AND source_key = ?",
            (source, target, source_key),
        ).fetchone()
        if not row:
            return None
        return {
            "source_text": row["source_text"],
            "translation": row["translation"],
            "alternatives": json.loads(row["alternatives"] or "[]"),
            "provider": row["provider"],
        }

    def set_cached(self, source: str, target: str, source_key: str, source_text: str,
                   translation: str, alternatives: list[str], provider: str) -> None:
        self._execute(
            "INSERT INTO translation_cache(source_lang, target_lang, source_key, source_text, "
            "translation, alternatives, provider, created_at) VALUES(?, ?, ?, ?, ?, ?, ?, ?) "
            "ON CONFLICT(source_lang, target_lang, source_key) DO UPDATE SET "
            "translation = excluded.translation, alternatives = excluded.alternatives, "
            "provider = excluded.provider, created_at = excluded.created_at",
            (source, target, source_key, source_text, translation,
             json.dumps(alternatives, ensure_ascii=False), provider, utcnow()),
        )


_SCHEMA = """
CREATE TABLE IF NOT EXISTS added_days (
    day TEXT PRIMARY KEY
);
CREATE TABLE IF NOT EXISTS completed_days (
    day TEXT PRIMARY KEY
);
CREATE TABLE IF NOT EXISTS schema_meta (
    key   TEXT PRIMARY KEY,
    value TEXT
);

CREATE TABLE IF NOT EXISTS words (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    text         TEXT NOT NULL,
    normalized   TEXT NOT NULL,
    source_lang  TEXT NOT NULL,
    target_lang  TEXT NOT NULL,
    status       TEXT NOT NULL DEFAULT 'new',
    favorite     INTEGER NOT NULL DEFAULT 0,
    created_at   TEXT NOT NULL,
    updated_at   TEXT NOT NULL,
    UNIQUE(normalized, source_lang, target_lang)
);
CREATE INDEX IF NOT EXISTS idx_words_pair ON words(source_lang, target_lang);
CREATE INDEX IF NOT EXISTS idx_words_status ON words(status);

CREATE TABLE IF NOT EXISTS word_details (
    word_id INTEGER PRIMARY KEY REFERENCES words(id) ON DELETE CASCADE,
    definition TEXT NOT NULL DEFAULT '',
    examples TEXT NOT NULL DEFAULT '[]'
);

CREATE TABLE IF NOT EXISTS meanings (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    word_id    INTEGER NOT NULL REFERENCES words(id) ON DELETE CASCADE,
    text       TEXT NOT NULL,
    origin     TEXT NOT NULL DEFAULT 'auto',
    position   INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_meanings_word ON meanings(word_id);

CREATE TABLE IF NOT EXISTS progress (
    word_id        INTEGER PRIMARY KEY REFERENCES words(id) ON DELETE CASCADE,
    due_at         TEXT,
    interval_days  REAL NOT NULL DEFAULT 0,
    ease           REAL NOT NULL DEFAULT 2.5,
    reps           INTEGER NOT NULL DEFAULT 0,
    lapses         INTEGER NOT NULL DEFAULT 0,
    last_review_at TEXT
);

CREATE TABLE IF NOT EXISTS srs_progress (
    word_id        INTEGER PRIMARY KEY REFERENCES words(id) ON DELETE CASCADE,
    ease_factor    REAL NOT NULL DEFAULT 2.5,
    interval_days  INTEGER NOT NULL DEFAULT 0,
    next_review    TEXT,
    last_reviewed  TEXT,
    review_count   INTEGER NOT NULL DEFAULT 0,
    correct_count  INTEGER NOT NULL DEFAULT 0,
    updated_at     TEXT
);
CREATE INDEX IF NOT EXISTS idx_srs_next_review ON srs_progress(next_review);

CREATE TABLE IF NOT EXISTS reviews (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    word_id       INTEGER NOT NULL REFERENCES words(id) ON DELETE CASCADE,
    reviewed_at   TEXT NOT NULL,
    rating        TEXT NOT NULL,
    previous_due  TEXT,
    new_due       TEXT,
    interval_days REAL,
    ease          REAL,
    reps          INTEGER
);
CREATE INDEX IF NOT EXISTS idx_reviews_word ON reviews(word_id);

CREATE TABLE IF NOT EXISTS translation_cache (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    source_lang TEXT NOT NULL,
    target_lang TEXT NOT NULL,
    source_key  TEXT NOT NULL,
    source_text TEXT NOT NULL,
    translation TEXT,
    alternatives TEXT,
    provider    TEXT,
    created_at  TEXT NOT NULL,
    UNIQUE(source_lang, target_lang, source_key)
);

CREATE TABLE IF NOT EXISTS settings (
    key   TEXT PRIMARY KEY,
    value TEXT
);
"""
