import json
import time

import pytest
from PySide6.QtCore import QCoreApplication

from core.api import build_dispatcher
from core.bridge import Bridge
from core.db import Database


@pytest.fixture
def api():
    return build_dispatcher(Database(":memory:"))


def test_notes_roundtrip(api):
    nid = api.call("notes.create", {})["data"]["id"]
    assert api.call("notes.update", {"id": nid, "title": "T", "body": "hello  world"})["ok"]
    got = api.call("notes.get", {"id": nid})["data"]
    assert (got["title"], got["body"]) == ("T", "hello  world")
    assert api.call("notes.list", {"query": "hello"})["data"][0]["preview"] == "hello world"
    api.call("notes.setPinned", {"id": nid, "pinned": True})
    assert api.call("notes.list", {"limit": 1})["data"][0]["pinned"] is True
    assert api.call("notes.delete", {"id": nid})["ok"]
    assert not api.call("notes.get", {"id": nid})["ok"]


def test_unknown_method_rejected(api):
    assert api.call("os.system", {"cmd": "id"})["ok"] is False


@pytest.mark.parametrize("payload", [{"id": "1"}, {"id": True}, {"id": 1.5}, {}])
def test_bad_types_rejected(api, payload):
    assert api.call("notes.get", payload)["ok"] is False


def test_non_object_payload_rejected(api):
    assert api.call("notes.list", ["x"])["ok"] is False


def test_settings_validation(api, tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    assert api.call("settings.set", {"key": "../../x", "value": "a"})["ok"] is False
    assert api.call("settings.set", {"key": "editor_cmd", "value": "sudo code"})["ok"] is False
    assert api.call("settings.set", {"key": "editor_cmd", "value": "kate"})["data"]["editor_cmd"] == "kate"
    r = api.call("settings.set", {"key": "start_in_tray", "value": True})
    assert r["data"]["start_in_tray"] is True
    assert (tmp_path / "autostart" / "nova.desktop").is_file()
    assert api.call("settings.set", {"key": "start_in_tray", "value": False})["data"]["start_in_tray"] is False
    assert not (tmp_path / "autostart" / "nova.desktop").exists()
    assert api.call("settings.set", {"key": "start_in_tray", "value": "yes"})["ok"] is False


def test_projects_and_workflows_through_api(api, tmp_path):
    r = api.call("projects.save", {"name": "demo", "folder": str(tmp_path), "ports": [3000], "terminalCmds": ["ls"]})
    assert r["ok"]
    assert api.call("projects.list", {})["data"][0]["name"] == "demo"
    assert api.call("projects.save", {"name": "x", "folder": "/definitely/not/here"})["ok"] is False
    wfs = api.call("workflows.list", {})["data"]
    assert {w["name"] for w in wfs} >= {"Start my coding session", "Prepare for a meeting"}
    bad = api.call("workflows.validate", {"steps": [{"type": "rm_rf"}]})["data"]
    assert bad["valid"] is False and "unknown type" in bad["errors"][0]


def test_meeting_through_api(api):
    assert api.call("meeting.state", {})["data"]["state"] == "idle"
    assert api.call("meeting.addNote", {"text": "x"})["ok"] is False
    api.call("meeting.start", {"title": "Standup"})
    assert api.call("meeting.start", {})["ok"] is False
    assert api.call("meeting.addNote", {"text": "hello"})["ok"]
    api.call("meeting.stop", {})
    s = api.call("meeting.sessions", {})["data"]
    assert s[0]["title"] == "Standup" and s[0]["noteCount"] == 1


def _wait(results, n, timeout=3):
    app = QCoreApplication.instance() or QCoreApplication([])
    end = time.time() + timeout
    while len(results) < n and time.time() < end:
        app.processEvents()
        time.sleep(0.01)


def test_async_bridge(api):
    b = Bridge(api)
    got = []
    b.result.connect(lambda i, raw: got.append((i, json.loads(raw))))
    b.call(1, "app.ping", "{}")
    b.call(2, "app.ping", "{not json")
    b.call(3, "app.ping", "x" * 9_000_001)
    b.call(4, "nope", "{}")
    _wait(got, 4)
    b.shutdown()
    by = dict(got)
    assert by[1]["ok"] is True
    assert by[2]["error"] == "Invalid JSON"
    assert by[3]["error"] == "Payload too large"
    assert by[4]["ok"] is False
