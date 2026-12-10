"""Notes: a plain SQLite store."""
import sqlite3
from datetime import datetime, timezone


MAX_TITLE = 200
MAX_BODY = 1_000_000


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def _like(q: str) -> str:
    esc = q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{esc}%"


class NoteStore:
    def __init__(self, db):
        self._db = db

    def create(self, title="", body="") -> int:
        now = _now()
        return self._db.execute(
            "INSERT INTO notes(title, body, pinned, created_at, updated_at) VALUES (?,?,0,?,?)",
            (title[:MAX_TITLE], body[:MAX_BODY], now, now),
        )

    def update(self, note_id: int, title: str, body: str) -> None:
        self._db.execute(
            "UPDATE notes SET title=?, body=?, updated_at=? WHERE id=?",
            (title[:MAX_TITLE], body[:MAX_BODY], _now(), note_id),
        )

    def set_pinned(self, note_id: int, pinned: bool) -> None:
        self._db.execute("UPDATE notes SET pinned=? WHERE id=?", (1 if pinned else 0, note_id))

    def delete(self, note_id: int) -> None:
        self._db.execute("DELETE FROM notes WHERE id=?", (note_id,))

    def get(self, note_id: int):
        return self._db.query_one("SELECT * FROM notes WHERE id=?", (note_id,))

    def list(self, query: str = "", limit: int = 0) -> list:
        sql, params = "SELECT * FROM notes", ()
        if query.strip():
            sql += " WHERE title LIKE ? ESCAPE '\\' OR body LIKE ? ESCAPE '\\'"
            params = (_like(query.strip()),) * 2
        sql += " ORDER BY pinned DESC, updated_at DESC, id DESC"
        if limit > 0:
            sql += f" LIMIT {int(limit)}"
        return self._db.query(sql, params)
