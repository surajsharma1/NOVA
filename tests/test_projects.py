import pytest

from core.db import Database
from core.projects import Launcher, ProjectStore, terminal_argv
from core.settings import Settings
from core.system import CommandError


@pytest.fixture
def env(tmp_path):
    db = Database(":memory:")
    return ProjectStore(db), Settings(db), tmp_path


def data(tmp, **kw):
    return {"name": "App", "folder": str(tmp), "editorCmd": "", "terminalCmds": ["npm run dev"], "ports": [3000], **kw}


def test_crud_and_find(env):
    store, _, tmp = env
    pid = store.save(data(tmp))
    p = store.get(pid)
    assert p["terminalCmds"] == ["npm run dev"] and p["ports"] == [3000]
    assert store.find("app")["id"] == pid and store.find(pid)["id"] == pid
    store.save(data(tmp, name="Renamed", ports=[]), pid)
    assert store.get(pid)["name"] == "Renamed"
    store.set_pinned(pid, True)
    assert store.list()[0]["pinned"] is True
    store.delete(pid)
    assert store.get(pid) is None
    assert tmp.exists()  # delete never touches files


@pytest.mark.parametrize("patch,msg", [
    ({"name": " "}, "name"), ({"folder": "/no/such/dir"}, "does not exist"),
    ({"ports": [0]}, "Ports"), ({"ports": ["80"]}, "Ports"),
    ({"terminalCmds": ["sudo reboot"]}, "privileges"), ({"editorCmd": "sudo code"}, "privileges"),
    ({"terminalCmds": "ls"}, "list"),
])
def test_validation(env, patch, msg):
    store, _, tmp = env
    with pytest.raises(CommandError, match=msg):
        store.save(data(tmp, **patch))


def test_terminal_argv_per_emulator():
    assert terminal_argv("konsole", "/w", ["npm", "run"]) == ["konsole", "--workdir", "/w", "--noclose", "-e", "npm", "run"]
    assert terminal_argv("gnome-terminal", "/w", ["ls"]) == ["gnome-terminal", "--working-directory=/w", "--", "ls"]
    assert terminal_argv("xterm", "/w", ["ls"]) == ["xterm", "-e", "ls"]


def test_launcher_starts_editor_terminals_and_checks_ports(env):
    store, settings, tmp = env
    calls = []
    launcher = Launcher(settings, spawn=lambda argv, cwd: calls.append((argv, cwd)),
                        port_in_use=lambda p: p == 3000)
    store.save(data(tmp, terminalCmds=["npm run dev", "docker compose up"], ports=[3000, 4000]))
    res = launcher.start(store.list()[0])
    assert res["ok"] and res["warnings"] == ["Port 3000 is already in use"]
    assert calls[0] == (["code", str(tmp)], str(tmp))        # default editor from settings
    assert calls[1][0][-3:] == ["npm", "run", "dev"] and calls[1][1] == str(tmp)
    assert len(calls) == 3


def test_launcher_reports_failures_but_continues(env):
    store, settings, tmp = env

    def spawn(argv, cwd):
        if argv[0] == "code":
            raise CommandError("Command not found: code")

    store.save(data(tmp))
    res = Launcher(settings, spawn=spawn, port_in_use=lambda p: False).start(store.list()[0])
    assert res["ok"] is False
    assert res["steps"][0]["error"] == "Command not found: code"
    assert res["steps"][1]["ok"] is True


def test_launcher_missing_folder(env):
    _, settings, tmp = env
    res = Launcher(settings).start({"folder": str(tmp / "gone"), "ports": [], "terminalCmds": [], "editorCmd": ""})
    assert res["ok"] is False
