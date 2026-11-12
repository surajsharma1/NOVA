"""Notes: a plain SQLite store (testable) and a Qt list model for QML."""
import sqlite3
from datetime import datetime, timezone

from PySide6.QtCore import QAbstractListModel, QModelIndex, Qt, Signal, Slot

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


def _friendly(iso: str) -> str:
    return datetime.fromisoformat(iso).astimezone().strftime("%b %d, %H:%M")


class NotesModel(QAbstractListModel):
    """QML-facing notes list. `error` carries messages for the UI toast."""
    error = Signal(str)
    ROLES = {
        Qt.UserRole + 1: b"noteId", Qt.UserRole + 2: b"title", Qt.UserRole + 3: b"preview",
        Qt.UserRole + 4: b"pinned", Qt.UserRole + 5: b"updated",
    }

    def __init__(self, store: NoteStore, parent=None):
        super().__init__(parent)
        self._store, self._query, self._rows = store, "", []
        self._reload()

    def roleNames(self):
        return self.ROLES

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self._rows)

    def data(self, index, role):
        if not index.isValid():
            return None
        n = self._rows[index.row()]
        return {
            b"noteId": n["id"], b"title": n["title"], b"pinned": bool(n["pinned"]),
            b"preview": " ".join(n["body"].split())[:90], b"updated": _friendly(n["updated_at"]),
        }.get(self.ROLES.get(role))

    def _reload(self):
        self.beginResetModel()
        self._rows = self._store.list(self._query)
        self.endResetModel()

    def _guard(self, fn, *args):
        try:
            result = fn(*args)
            self._reload()
            return result
        except sqlite3.Error as e:
            self.error.emit(f"Notes database error: {e}")

    @Slot(str)
    def setQuery(self, q: str):
        self._query = q
        self._reload()

    @Slot(result=int)
    def newNote(self) -> int:
        return self._guard(self._store.create) or -1

    @Slot(int, str, str)
    def save(self, note_id: int, title: str, body: str):
        self._guard(self._store.update, note_id, title, body)

    @Slot(int)
    def togglePin(self, note_id: int):
        n = self._store.get(note_id)
        if n:
            self._guard(self._store.set_pinned, note_id, not n["pinned"])

    @Slot(int)
    def remove(self, note_id: int):
        self._guard(self._store.delete, note_id)

    @Slot(int, result="QVariantMap")
    def load(self, note_id: int):
        n = self._store.get(note_id) or {}
        return {"title": n.get("title", ""), "body": n.get("body", ""), "pinned": bool(n.get("pinned"))}
