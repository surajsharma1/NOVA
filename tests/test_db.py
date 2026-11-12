import os
import stat

import pytest

from core.db import Database
from core.settings import Settings


def test_migration_creates_all_tables():
    db = Database(":memory:")
    names = {r["name"] for r in db.query("SELECT name FROM sqlite_master WHERE type='table'")}
    assert {"notes", "projects", "workflows", "meeting_sessions", "meeting_notes",
            "settings", "schema_version", "recordings"} <= names
    assert db.schema_version() == 3


def test_migrate_is_idempotent(tmp_path):
    p = tmp_path / "n.db"
    Database(p).close()
    db = Database(p)
    assert db.query_one("SELECT COUNT(*) AS c FROM schema_version")["c"] == 3


def test_db_file_is_private(tmp_path):
    p = tmp_path / "sub" / "n.db"
    Database(p).close()
    assert stat.S_IMODE(os.stat(p).st_mode) == 0o600
    assert stat.S_IMODE(os.stat(p.parent).st_mode) == 0o700


def test_parameters_are_not_interpolated():
    db = Database(":memory:")
    evil = "x'); DROP TABLE notes;--"
    db.execute("INSERT INTO notes(title,body,created_at,updated_at) VALUES (?,?,?,?)", (evil, "", "t", "t"))
    assert db.query_one("SELECT title FROM notes")["title"] == evil


def test_foreign_keys_enforced():
    import sqlite3
    db = Database(":memory:")
    with pytest.raises(sqlite3.IntegrityError):
        db.execute("INSERT INTO meeting_notes(session_id, offset_s, text) VALUES (99, 0, 'x')")


def test_settings_defaults_and_roundtrip():
    s = Settings(Database(":memory:"))
    assert s.get("editor_cmd") == "code"
    s.set("editor_cmd", "kate")
    s.set("editor_cmd", "nvim")
    assert s.get("editor_cmd") == "nvim"
    assert s.all()["terminal_cmd"] == "konsole"
    s.set("start_in_tray", 1)
    assert s.get_bool("start_in_tray")
