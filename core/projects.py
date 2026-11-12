"""Projects: saved workspaces plus a launcher (editor + terminals + port check)."""
import json
import os

from core import system
from core.system import CommandError, safe_argv, valid_port

MAX_TERMINALS = 20
MAX_PORTS = 20


def terminal_argv(term: str, folder: str, argv: list) -> list:
    """Wrap argv so it runs in `folder` inside the configured terminal emulator."""
    t = safe_argv(term)
    name = os.path.basename(t[0])
    if name == "konsole":
        return t + ["--workdir", folder, "--noclose", "-e", *argv]
    if name == "gnome-terminal":
        return t + [f"--working-directory={folder}", "--", *argv]
    return t + ["-e", *argv]


def _row_out(r: dict) -> dict:
    return {"id": r["id"], "name": r["name"], "folder": r["folder"], "editorCmd": r["editor_cmd"],
            "terminalCmds": json.loads(r["terminal_cmds_json"]), "ports": json.loads(r["ports_json"]),
            "pinned": bool(r["pinned"])}


def normalize(data: dict) -> dict:
    """Validate user input; raises CommandError with a friendly message."""
    name = data.get("name")
    if not isinstance(name, str) or not name.strip() or len(name) > 100:
        raise CommandError("Project name is required (max 100 characters)")
    folder = data.get("folder")
    if not isinstance(folder, str) or not folder.strip():
        raise CommandError("Project folder is required")
    folder = os.path.abspath(os.path.expanduser(folder.strip()))
    if not os.path.isdir(folder):
        raise CommandError(f"Folder does not exist: {folder}")
    editor = data.get("editorCmd", "")
    if not isinstance(editor, str):
        raise CommandError("Editor command must be text")
    if editor.strip():
        safe_argv(editor)
    terms = data.get("terminalCmds", [])
    if not isinstance(terms, list) or len(terms) > MAX_TERMINALS or not all(isinstance(t, str) for t in terms):
        raise CommandError(f"Terminal commands must be a list of up to {MAX_TERMINALS} strings")
    terms = [t.strip() for t in terms if t.strip()]
    for t in terms:
        safe_argv(t)
    ports = data.get("ports", [])
    if not isinstance(ports, list) or len(ports) > MAX_PORTS or not all(valid_port(p) for p in ports):
        raise CommandError("Ports must be whole numbers between 1 and 65535")
    return {"name": name.strip(), "folder": folder, "editor_cmd": editor.strip(),
            "terminal_cmds": terms, "ports": ports, "pinned": bool(data.get("pinned", False))}


class ProjectStore:
    def __init__(self, db):
        self._db = db

    def list(self) -> list:
        rows = self._db.query("SELECT * FROM projects ORDER BY pinned DESC, name COLLATE NOCASE")
        return [_row_out(r) for r in rows]

    def get(self, project_id: int):
        r = self._db.query_one("SELECT * FROM projects WHERE id=?", (project_id,))
        return _row_out(r) if r else None

    def find(self, ref):
        """Look up by numeric id or by (case-insensitive) name."""
        if isinstance(ref, int) and not isinstance(ref, bool):
            return self.get(ref)
        r = self._db.query_one("SELECT * FROM projects WHERE name = ? COLLATE NOCASE", (str(ref),))
        return _row_out(r) if r else None

    def save(self, data: dict, project_id=None) -> int:
        p = normalize(data)
        args = (p["name"], p["folder"], p["editor_cmd"], json.dumps(p["terminal_cmds"]),
                json.dumps(p["ports"]), int(p["pinned"]))
        if project_id is None:
            return self._db.execute(
                "INSERT INTO projects(name, folder, editor_cmd, terminal_cmds_json, ports_json, pinned) "
                "VALUES (?,?,?,?,?,?)", args)
        if not self.get(project_id):
            raise CommandError("Project not found")
        self._db.execute(
            "UPDATE projects SET name=?, folder=?, editor_cmd=?, terminal_cmds_json=?, ports_json=?, pinned=? "
            "WHERE id=?", args + (project_id,))
        return project_id

    def set_pinned(self, project_id: int, pinned: bool) -> None:
        self._db.execute("UPDATE projects SET pinned=? WHERE id=?", (int(pinned), project_id))

    def delete(self, project_id: int) -> None:
        """Removes the saved entry only; the folder on disk is never touched."""
        self._db.execute("DELETE FROM projects WHERE id=?", (project_id,))


class Launcher:
    """Starts a project. Each part is attempted independently and reported."""

    def __init__(self, settings, spawn=system.spawn, port_in_use=system.port_in_use):
        self._settings, self._spawn, self._port_in_use = settings, spawn, port_in_use

    def start(self, project: dict) -> dict:
        folder, steps, warnings = project["folder"], [], []
        if not os.path.isdir(folder):
            return {"ok": False, "steps": [{"what": "folder", "ok": False, "error": f"Folder missing: {folder}"}],
                    "warnings": []}
        for port in project["ports"]:
            if self._port_in_use(port):
                warnings.append(f"Port {port} is already in use")

        def attempt(what, make_argv):
            try:
                self._spawn(make_argv(), folder)
                steps.append({"what": what, "ok": True})
            except CommandError as e:
                steps.append({"what": what, "ok": False, "error": str(e)})

        attempt("editor", lambda: safe_argv(project["editorCmd"] or self._settings.get("editor_cmd")) + [folder])
        term = self._settings.get("terminal_cmd")
        for cmd in project["terminalCmds"]:
            attempt(f"terminal: {cmd}", lambda c=cmd: terminal_argv(term, folder, safe_argv(c)))
        return {"ok": all(s["ok"] for s in steps), "steps": steps, "warnings": warnings}
