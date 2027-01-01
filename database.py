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

# Stable internal identifiers for learning status.
STATUS_NEW = "new"
STATUS_LEARNING = "learning"
STATUS_REVIEW = "review"
STATUS_MASTERED = "mastered"

ALL_STATUSES = (STATUS_NEW, STATUS_LEARNING, STATUS_REVIEW, STATUS_MASTERED)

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
        self._ensure_progress(word_id, now)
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

    def _ensure_progress(self, word_id: int, due_at: str | None = None) -> None:
        self._execute(
            "INSERT OR IGNORE INTO progress(word_id, due_at, interval_days, ease, reps, lapses) "
            "VALUES(?, ?, 0, 2.5, 0, 0)",
            (word_id, due_at or utcnow()),
        )

    def get_progress(self, word_id: int) -> dict:
        row = self._conn().execute(
            "SELECT due_at, interval_days, ease, reps, lapses, last_review_at "
            "FROM progress WHERE word_id = ?",
            (word_id,),
        ).fetchone()
        return dict(row) if row else {
            "due_at": None, "interval_days": 0, "ease": 2.5,
            "reps": 0, "lapses": 0, "last_review_at": None,
        }

    def update_progress(self, word_id: int, **fields) -> None:
        allowed = {"due_at", "interval_days", "ease", "reps", "lapses", "last_review_at"}
        sets = {k: v for k, v in fields.items() if k in allowed}
        if not sets:
            return
        columns = ", ".join(f"{k} = ?" for k in sets)
        params = list(sets.values()) + [word_id]
        self._execute(f"UPDATE progress SET {columns} WHERE word_id = ?", tuple(params))

    def due_words(self, source: str, target: str, now: str, limit: int | None = None) -> list[dict]:
        query = (
            "SELECT w.* FROM words w JOIN progress p ON p.word_id = w.id "
            "WHERE w.source_lang = ? AND w.target_lang = ? "
            "AND (p.due_at IS NULL OR p.due_at <= ?) "
            "ORDER BY p.due_at ASC"
        )
        params: list = [source, target, now]
        if limit:
            query += " LIMIT ?"
            params.append(limit)
        rows = self._conn().execute(query, tuple(params)).fetchall()
        return [self._word_dict(row) for row in rows]

    def due_count(self, source: str, target: str, now: str) -> int:
        row = self._conn().execute(
            "SELECT COUNT(*) AS c FROM words w JOIN progress p ON p.word_id = w.id "
            "WHERE w.source_lang = ? AND w.target_lang = ? "
            "AND (p.due_at IS NULL OR p.due_at <= ?)",
            (source, target, now),
        ).fetchone()
        return row["c"]

    def review_queue(self, cutoff: str, source=None, target=None) -> list[dict]:
        query = ("SELECT w.* FROM words w JOIN progress p ON p.word_id=w.id "
                 "WHERE (p.due_at IS NULL OR julianday(p.due_at)<=julianday(?))")
        params = [cutoff]
        if source is not None and target is not None:
            query += " AND w.source_lang=? AND w.target_lang=?"
            params.extend((source, target))
        query += " ORDER BY p.due_at, w.id"
        return [self._word_dict(row) for row in self._conn().execute(query, params).fetchall()]

    def record_review(self, word_id, rating, previous_due, outcome, reviewed_at) -> None:
        """Persist the schedule and its history together."""
        conn = self._conn()
        with self._write_lock, conn:
            conn.execute(
                "UPDATE progress SET due_at=?, interval_days=?, ease=?, reps=?, lapses=?, "
                "last_review_at=? WHERE word_id=?",
                (outcome.due_at, outcome.interval_days, outcome.ease, outcome.reps,
                 outcome.lapses, reviewed_at, word_id))
            conn.execute("UPDATE words SET status=?, updated_at=? WHERE id=?",
                         (outcome.status, reviewed_at, word_id))
            conn.execute(
                "INSERT INTO reviews(word_id,reviewed_at,rating,previous_due,new_due,interval_days,ease,reps) "
                "VALUES(?,?,?,?,?,?,?,?)",
                (word_id, reviewed_at, rating, previous_due, outcome.due_at,
                 outcome.interval_days, outcome.ease, outcome.reps))
            pending = conn.execute(
                "SELECT 1 FROM progress WHERE due_at IS NULL OR julianday(due_at)<julianday(?) LIMIT 1",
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
        successful = count("SELECT COUNT(*) FROM reviews WHERE rating IN ('easy','remembered','hard') "
                           "AND julianday(reviewed_at)<julianday(?) "
                           "AND (? IS NULL OR julianday(reviewed_at)>=julianday(?))", (end, start, start))
        due = count("SELECT COUNT(*) FROM progress WHERE due_at IS NULL OR julianday(due_at)<julianday(?)",
                    (today_end,))
        ready = count("SELECT COUNT(*) FROM progress WHERE due_at IS NULL OR julianday(due_at)<=julianday(?)",
                      (now,))
        done = count("SELECT COUNT(DISTINCT r.word_id) FROM reviews r JOIN progress p ON p.word_id=r.word_id "
                     "WHERE julianday(r.reviewed_at)>=julianday(?) AND julianday(r.reviewed_at)<julianday(?) "
                     "AND julianday(p.due_at)>=julianday(?)", (today_start, today_end, today_end))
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
        due = self.due_count(source, target, now)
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
            "AND r.rating IN ('remembered', 'easy')",
            (source, target),
        ).fetchone()["c"]
        accuracy = (good / reviews * 100) if reviews else 0.0
        return {
            "total": total,
            "due": due,
            "reviews": reviews,
            "accuracy": accuracy,
            "mastered": by_status.get(STATUS_MASTERED, 0),
            "learning": by_status.get(STATUS_LEARNING, 0) + by_status.get(STATUS_NEW, 0),
            "review": by_status.get(STATUS_REVIEW, 0),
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
