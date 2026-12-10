"""Stand-ins for NOVA's engine, shared by the tests/test_assistant_sections*.py files: a Dispatcher-shaped object with canned answers that records every call."""
from datetime import datetime, timezone

from assistant.sections import build_sections

NOW = datetime(2026, 12, 2, 10, 0, tzinfo=timezone.utc)


class FakeApi:
    """api.call(method, payload) -> {"ok": ..., "data" | "error"}; `data` maps a method to a value or to a function of the payload; an Exception value is an error."""

    def __init__(self, data=None, locked=""):
        self.data, self.calls, self.locked = dict(data or {}), [], locked

    def call(self, method, payload, external=False):
        self.calls.append((method, payload))
        if method not in self.data:
            return {"ok": False, "error": f"Unknown method: {method}"}
        value = self.data[method]
        value = value(payload) if callable(value) else value
        if isinstance(value, Exception):
            return {"ok": False, "error": str(value)}
        return {"ok": True, "data": value}

    def gate(self, method):
        return self.locked or None

    def methods(self):
        return [m for m, _ in self.calls]

    def payloads(self, method):
        return [p for m, p in self.calls if m == method]


def sections(api, navigate=None, accounts=("google",)):
    return build_sections(api.call, locked=lambda: api.locked, navigate=navigate, now=lambda: NOW, accounts=(lambda: list(accounts)) if accounts is not None else None)


NOTES = [
    {"id": 1, "title": "Shopping", "pinned": True, "preview": "milk eggs", "updatedAt": "2026-12-01T10:00:00.000+00:00"},
    {"id": 2, "title": "Budget 2026", "pinned": False, "preview": "rent", "updatedAt": "2026-11-30T10:00:00.000+00:00"},
    {"id": 3, "title": "Budget ideas", "pinned": False, "preview": "cut costs", "updatedAt": "2026-11-29T10:00:00.000+00:00"},
    {"id": 4, "title": "Trip", "pinned": False, "preview": "", "updatedAt": "2026-11-28T10:00:00.000+00:00"},
]
BODIES = {1: "milk\neggs", 2: "rent is due on the first", 3: "cut costs", 4: ""}
PROJECTS = [{"id": 1, "name": "NOVA", "folder": "/home/u/nova", "pinned": True, "terminalCmds": [], "ports": [], "editorCmd": ""},
            {"id": 2, "name": "Portfolio site", "folder": "/home/u/site", "pinned": False, "terminalCmds": [], "ports": [], "editorCmd": ""}]
BOXES = [{"id": "aaa111", "name": "web", "image": "nginx", "status": "Up 2 hours", "ports": ""}, {"id": "bbb222", "name": "web-db", "image": "postgres", "status": "Up 2 hours", "ports": ""}]
ALL_BOXES = [{**BOXES[0], "state": "running"}, {**BOXES[1], "state": "running"}, {"id": "ccc333", "name": "cache", "image": "redis", "status": "Exited", "ports": "", "state": "exited"}]
FLOWS = [{"id": 1, "name": "Deploy", "description": "ship it", "steps": [{}, {}], "builtin": False}, {"id": 2, "name": "Morning setup", "description": "", "steps": [{}], "builtin": True}]


def base_data():
    return {
        "notes.list": lambda p: [n for n in NOTES if not p.get("query") or p["query"].lower() in (n["title"] + n["preview"]).lower()],
        "notes.get": lambda p: {**next(n for n in NOTES if n["id"] == p["id"]), "body": BODIES[p["id"]]},
        "notes.create": {"id": 9}, "notes.update": {"updatedAt": "x"}, "notes.setPinned": None, "notes.delete": None,
        "projects.list": PROJECTS, "projects.start": {"ok": True, "steps": [{"what": "editor", "ok": True}], "warnings": []}, "projects.setPinned": None,
        "docker.ps": {"status": "ok", "message": "2 containers running", "containers": BOXES},
        "docker.overview": {"status": "ok", "message": "", "containers": ALL_BOXES, "images": [], "usage": [], "services": []},
        "docker.logs": {"text": "line one\nline two\nGET /health 200\n", "truncated": False}, "docker.action": {"ok": True, "message": "Restarted"},
        "docker.prune": {"ok": True, "message": "Cleaned up. Freed 1.2 GB."},
        "workflows.list": FLOWS, "workflows.run": {"runId": 5}, "workflows.stop": None,
        "workflows.status": {"runId": 5, "workflowId": 1, "name": "Deploy", "status": "running", "log": [{"level": "info", "message": "step one"}], "total": 1},
        "meeting.state": {"state": "idle", "sessionId": None, "title": "", "elapsed": 0}, "meeting.start": {"state": "running", "sessionId": 3, "title": "Standup", "elapsed": 0},
        "meeting.stop": {"sessionId": 3, "duration": 720}, "meeting.pause": {"state": "paused"}, "meeting.resume": {"state": "running"}, "meeting.addNote": {"id": 1, "offset": 90, "text": "budget"},
        "meeting.sessions": [{"id": 3, "title": "Standup", "duration": 1800}],
        "meeting.session": {"id": 3, "title": "Standup", "duration": 1800, "notes": [{"id": 1, "offset": 60, "text": "ship on monday"}, {"id": 2, "offset": 120, "text": "budget approved"}]},
        "music.local.state": {"online": True, "status": "Stopped", "title": ""}, "music.state": {"online": False}, "music.local.command": None, "music.command": None,
        "storage.catalog": [{"id": "trash", "label": "Trash", "hint": "empty it", "root": False}, {"id": "logs", "label": "System logs", "hint": "old logs", "root": True}],
        "settings.getAll": {"theme_source": "system", "performance": "full", "speech_languages": "en,hi", "voice_language": "en", "editor_cmd": "code", "mic_source": ""},
        "settings.set": lambda p: {p["key"]: p["value"]},
        "mail.status": [{"id": "google", "connected": True}, {"id": "microsoft", "connected": False}],
        "tasks.list": [{"id": "t1", "title": "Call mom", "done": False}, {"id": "t2", "title": "Buy milk", "done": False}, {"id": "t3", "title": "Buy bread", "done": False}],
        "tasks.done": {}, "tasks.delete": {}, "cal.create": {}, "cal.delete": {},
        "cal.list": [{"id": "e1", "title": "Standup", "start": "2026-12-03T09:00:00Z", "end": "2026-12-03T09:15:00Z", "allDay": False}],
        "contacts.list": [{"id": "c1", "name": "Tarun Kumar", "email": "tarun@example.com", "phone": "+91 98765 43210"}],
    }
