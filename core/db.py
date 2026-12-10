"""SQLite layer: private DB file, parameterized queries only, simple migrations."""
import os
import sqlite3
import threading
from pathlib import Path

MIGRATIONS = [
    # v1: full v1 data model
    """
    CREATE TABLE notes(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        title TEXT NOT NULL DEFAULT '',
        body TEXT NOT NULL DEFAULT '',
        pinned INTEGER NOT NULL DEFAULT 0,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL);
    CREATE TABLE projects(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        folder TEXT NOT NULL,
        editor_cmd TEXT NOT NULL DEFAULT '',
        terminal_cmds_json TEXT NOT NULL DEFAULT '[]',
        ports_json TEXT NOT NULL DEFAULT '[]',
        pinned INTEGER NOT NULL DEFAULT 0);
    CREATE TABLE workflows(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        description TEXT NOT NULL DEFAULT '',
        steps_json TEXT NOT NULL DEFAULT '[]',
        builtin INTEGER NOT NULL DEFAULT 0);
    CREATE TABLE meeting_sessions(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        title TEXT NOT NULL DEFAULT '',
        started_at TEXT NOT NULL,
        ended_at TEXT,
        duration_s INTEGER NOT NULL DEFAULT 0);
    CREATE TABLE meeting_notes(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        session_id INTEGER NOT NULL REFERENCES meeting_sessions(id) ON DELETE CASCADE,
        offset_s INTEGER NOT NULL,
        text TEXT NOT NULL);
    CREATE TABLE settings(key TEXT PRIMARY KEY, value TEXT NOT NULL);
    """,
    # v2: wall-clock note times + screen recordings
    """
    ALTER TABLE meeting_notes ADD COLUMN created_at REAL;
    CREATE TABLE recordings(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        session_id INTEGER REFERENCES meeting_sessions(id) ON DELETE SET NULL,
        title TEXT NOT NULL DEFAULT '',
        mode TEXT NOT NULL DEFAULT 'screen',
        audio TEXT NOT NULL DEFAULT 'none',
        path TEXT NOT NULL DEFAULT '',
        started_wall REAL NOT NULL,
        duration_s INTEGER NOT NULL DEFAULT 0,
        size_bytes INTEGER NOT NULL DEFAULT 0,
        status TEXT NOT NULL DEFAULT 'starting',
        error TEXT NOT NULL DEFAULT '');
    """,
    # v3: meeting prep (agenda/context/attached notes), auto-output bookkeeping, AI Q&A log
    """
    ALTER TABLE meeting_sessions ADD COLUMN agenda TEXT NOT NULL DEFAULT '';
    ALTER TABLE meeting_sessions ADD COLUMN context TEXT NOT NULL DEFAULT '';
    ALTER TABLE meeting_sessions ADD COLUMN file_stem TEXT NOT NULL DEFAULT '';
    ALTER TABLE meeting_sessions ADD COLUMN note_id INTEGER;
    ALTER TABLE meeting_sessions ADD COLUMN export_path TEXT NOT NULL DEFAULT '';
    CREATE TABLE meeting_attachments(
        session_id INTEGER NOT NULL REFERENCES meeting_sessions(id) ON DELETE CASCADE,
        note_id INTEGER NOT NULL REFERENCES notes(id) ON DELETE CASCADE,
        PRIMARY KEY(session_id, note_id));
    CREATE TABLE meeting_ai(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        session_id INTEGER NOT NULL REFERENCES meeting_sessions(id) ON DELETE CASCADE,
        question TEXT NOT NULL, answer TEXT NOT NULL, created_at REAL NOT NULL);
    """,
]


def default_path() -> Path:
    base = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
    return Path(base) / "nova" / "nova.db"


class Database:
    def __init__(self, path=None):
        self._lock = threading.RLock()
        if path == ":memory:":
            self.path = ":memory:"
        else:
            p = Path(path) if path else default_path()
            p.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            os.close(os.open(p, os.O_CREAT | os.O_RDWR, 0o600))  # owner-only file
            self.path = str(p)
        self._conn = sqlite3.connect(self.path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA foreign_keys=ON")
        self.migrate()

    def migrate(self):
        with self._lock:
            self._conn.execute("CREATE TABLE IF NOT EXISTS schema_version(version INTEGER NOT NULL)")
            row = self._conn.execute("SELECT MAX(version) AS v FROM schema_version").fetchone()
            current = row["v"] or 0
            for i, script in enumerate(MIGRATIONS[current:], start=current + 1):
                self._conn.executescript(script)
                self._conn.execute("INSERT INTO schema_version(version) VALUES (?)", (i,))
                self._conn.commit()

    def schema_version(self) -> int:
        return self.query_one("SELECT MAX(version) AS v FROM schema_version")["v"]

    def execute(self, sql, params=()) -> int:
        """Run a write; returns lastrowid. Always pass values via params."""
        with self._lock:
            try:
                cur = self._conn.execute(sql, params)
                self._conn.commit()
                return cur.lastrowid
            except sqlite3.Error:
                self._conn.rollback()
                raise

    def execute_returning(self, sql, params=()) -> list:
        """Run a write that ends in RETURNING and give back the affected rows, all in one atomic step (so two callers can never claim the same row)."""
        with self._lock:
            try:
                rows = [dict(r) for r in self._conn.execute(sql, params).fetchall()]
                self._conn.commit()
                return rows
            except sqlite3.Error:
                self._conn.rollback()
                raise

    def query(self, sql, params=()) -> list:
        with self._lock:
            return [dict(r) for r in self._conn.execute(sql, params).fetchall()]

    def query_one(self, sql, params=()):
        rows = self.query(sql, params)
        return rows[0] if rows else None

    def close(self):
        with self._lock:
            self._conn.close()
