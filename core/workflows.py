"""Workflow definitions: strict step validation, SQLite store, built-ins."""
import json
from urllib.parse import urlparse

from core.system import CommandError, safe_argv, valid_port

MAX_STEPS = 100
COMMON = {"type", "continue_on_error", "label"}


class WorkflowError(ValueError):
    def __init__(self, errors):
        self.errors = errors if isinstance(errors, list) else [errors]
        super().__init__("; ".join(self.errors))


def _num(v, lo, hi):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and lo <= v <= hi


def _text(v):
    return isinstance(v, str) and bool(v.strip())


def _check_url(step):
    u = urlparse(step["url"]) if isinstance(step["url"], str) else None
    if not u or u.scheme not in ("http", "https") or not u.netloc:
        raise ValueError("'url' must be an http(s) address")


def _check_args(step):
    a = step["args"]
    if not isinstance(a, list) or not a or not all(isinstance(x, str) for x in a):
        raise ValueError("'args' must be a non-empty list of strings")
    safe_argv(a)


# type -> (required keys, optional keys, extra validator)
SPECS = {
    "open_folder": ({"path": _text}, {}, None),
    "open_url": ({"url": _text}, {}, _check_url),
    "run_command": ({"args": lambda v: True}, {"cwd": _text, "timeout": lambda v: _num(v, 1, 3600)}, _check_args),
    "wait": ({"seconds": lambda v: _num(v, 0, 3600)}, {}, None),
    "check_port": ({"port": valid_port}, {"expect": lambda v: v in ("open", "free"),
                                           "timeout": lambda v: _num(v, 0, 300)}, None),
    "start_project": ({"project": lambda v: _text(v) or (isinstance(v, int) and not isinstance(v, bool))}, {}, None),
    "create_note": ({"title": _text}, {"body": lambda v: isinstance(v, str)}, None),
}


def validate_steps(steps) -> list:
    """Returns the steps if valid; raises WorkflowError listing every problem."""
    if not isinstance(steps, list):
        raise WorkflowError("Steps must be a list")
    if not steps:
        raise WorkflowError("Add at least one step")
    if len(steps) > MAX_STEPS:
        raise WorkflowError(f"Too many steps (max {MAX_STEPS})")
    errors = []
    for i, s in enumerate(steps, start=1):
        pre = f"Step {i}: "
        if not isinstance(s, dict):
            errors.append(pre + "must be an object")
            continue
        spec = SPECS.get(s.get("type"))
        if spec is None:
            errors.append(pre + f"unknown type {s.get('type')!r} (allowed: {', '.join(SPECS)})")
            continue
        required, optional, extra = spec
        for k in s:
            if k not in required and k not in optional and k not in COMMON:
                errors.append(pre + f"unknown field '{k}'")
        for k, ok in required.items():
            if k not in s:
                errors.append(pre + f"missing '{k}'")
            elif not ok(s[k]):
                errors.append(pre + f"invalid '{k}'")
        for k, ok in optional.items():
            if k in s and not ok(s[k]):
                errors.append(pre + f"invalid '{k}'")
        if "continue_on_error" in s and not isinstance(s["continue_on_error"], bool):
            errors.append(pre + "'continue_on_error' must be true or false")
        if extra and not any(e.startswith(pre) for e in errors):
            try:
                extra(s)
            except (ValueError, CommandError) as e:
                errors.append(pre + str(e))
    if errors:
        raise WorkflowError(errors)
    return steps


def sentence(step: dict) -> str:
    """One plain-English line for a step (used in the run log; the UI has its own friendlier form)."""
    t = step.get("type")
    if t == "open_url":
        return f"Open {step['url']} in your browser"
    if t == "open_folder":
        return f"Open the folder {step['path']}"
    if t == "start_project":
        return f"Start your project “{step['project']}”"
    if t == "wait":
        n = step["seconds"]
        return f"Wait {n:g} second{'' if n == 1 else 's'}"
    if t == "check_port":
        want = "free" if step.get("expect") == "free" else "ready"
        return f"Wait until port {step['port']} on this computer is {want}"
    if t == "create_note":
        return f"Create the note “{step['title']}”"
    if t == "run_command":
        return "Run: " + " ".join(step["args"])
    return str(t)


TEMPLATES = [
    {"id": "project", "name": "Start working on a project", "icon": "▶",
     "about": "Opens your editor and terminals, waits until your app is running, then opens it in the browser.",
     "needs": "Choose your project and check the port number (the address number, e.g. 3000).",
     "steps": [{"type": "start_project", "project": ""}, {"type": "wait", "seconds": 2},
               {"type": "check_port", "port": 3000, "timeout": 30}, {"type": "open_url", "url": "http://localhost:3000"}]},
    {"id": "morning", "name": "Open my morning websites", "icon": "☀",
     "about": "Opens the websites you check first thing. Change the addresses to yours.",
     "needs": "Replace the example addresses with your own.",
     "steps": [{"type": "open_url", "url": "https://mail.google.com"}, {"type": "open_url", "url": "https://calendar.google.com"}]},
    {"id": "meeting", "name": "Prepare for a meeting", "icon": "✎",
     "about": "Creates a fresh note with an agenda to fill in, dated today.",
     "needs": "",
     "steps": [{"type": "create_note", "title": "Meeting notes {date}", "body": "Agenda:\n\nAction items:\n"}]},
    {"id": "folder", "name": "Open my work folder", "icon": "▣",
     "about": "Opens a folder in your file manager.",
     "needs": "Type the folder you want (for example /home/you/Documents).",
     "steps": [{"type": "open_folder", "path": "~/Documents"}]},
]

BUILTINS = [
    ("Start my coding session",
     "Starts one of your projects, waits until it is ready, then opens it in your browser. First open it and choose your project.",
     [{"type": "start_project", "project": "my-app"}, {"type": "wait", "seconds": 2},
      {"type": "check_port", "port": 3000}, {"type": "open_url", "url": "http://localhost:3000"}]),
    ("Prepare for a meeting",
     "Creates a fresh note with an agenda to fill in, dated today.",
     [{"type": "create_note", "title": "Meeting notes {date}", "body": "Agenda:\n\nAction items:\n"}]),
]


def _out(r: dict) -> dict:
    return {"id": r["id"], "name": r["name"], "description": r["description"],
            "steps": json.loads(r["steps_json"]), "builtin": bool(r["builtin"])}


class WorkflowStore:
    def __init__(self, db):
        self._db = db
        self.seed_builtins()

    def seed_builtins(self):
        for name, desc, steps in BUILTINS:
            row = self._db.query_one("SELECT id FROM workflows WHERE builtin=1 AND name=?", (name,))
            if not row:
                self._db.execute("INSERT INTO workflows(name, description, steps_json, builtin) VALUES (?,?,?,1)",
                                 (name, desc, json.dumps(steps)))
            else:   # our wording may improve between versions; your steps are never touched
                self._db.execute("UPDATE workflows SET description=? WHERE id=?", (desc, row["id"]))

    def list(self) -> list:
        return [_out(r) for r in self._db.query("SELECT * FROM workflows ORDER BY builtin DESC, name COLLATE NOCASE")]

    def get(self, wf_id: int):
        r = self._db.query_one("SELECT * FROM workflows WHERE id=?", (wf_id,))
        return _out(r) if r else None

    def save(self, name, description, steps, wf_id=None) -> int:
        if not _text(name) or len(name) > 100:
            raise WorkflowError("Workflow name is required (max 100 characters)")
        if not isinstance(description, str) or len(description) > 500:
            raise WorkflowError("Description must be text (max 500 characters)")
        steps = validate_steps(steps)
        if wf_id is None:
            return self._db.execute("INSERT INTO workflows(name, description, steps_json, builtin) VALUES (?,?,?,0)",
                                    (name.strip(), description, json.dumps(steps)))
        if not self.get(wf_id):
            raise WorkflowError("Workflow not found")
        self._db.execute("UPDATE workflows SET name=?, description=?, steps_json=? WHERE id=?",
                         (name.strip(), description, json.dumps(steps), wf_id))
        return wf_id

    def delete(self, wf_id: int) -> None:
        wf = self.get(wf_id)
        if wf and wf["builtin"]:
            raise WorkflowError("Built-in workflows can be edited but not deleted")
        self._db.execute("DELETE FROM workflows WHERE id=?", (wf_id,))
