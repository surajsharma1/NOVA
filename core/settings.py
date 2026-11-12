"""Key/value settings stored in SQLite, with defaults."""
DEFAULTS = {
    "editor_cmd": "code",
    "terminal_cmd": "konsole",
    "start_in_tray": "0",
}


class Settings:
    def __init__(self, db):
        self._db = db

    def get(self, key: str) -> str:
        row = self._db.query_one("SELECT value FROM settings WHERE key=?", (key,))
        return row["value"] if row else DEFAULTS.get(key, "")

    def set(self, key: str, value) -> None:
        self._db.execute(
            "INSERT INTO settings(key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (key, str(value)),
        )

    def get_bool(self, key: str) -> bool:
        return self.get(key) == "1"

    def all(self) -> dict:
        out = dict(DEFAULTS)
        out.update({r["key"]: r["value"] for r in self._db.query("SELECT key, value FROM settings")})
        return out
