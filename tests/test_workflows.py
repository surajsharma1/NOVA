import json
import threading
import time

import pytest

from core.db import Database
from core.system import CommandError
from core.workflow_runner import StepError, StopRun, SystemActions, WorkflowRunner, WorkflowService
from core.workflows import SPECS, WorkflowError, WorkflowStore, validate_steps


class FakeActions:
    """Records calls instead of touching the system."""

    def __init__(self, fail=None, open_after=0):
        self.calls, self.fail, self.polls, self.open_after = [], fail or {}, 0, open_after

    def _do(self, name, *args):
        self.calls.append((name, *args))
        if name in self.fail:
            raise self.fail[name]

    def open_folder(self, path): self._do("open_folder", path)
    def open_url(self, url): self._do("open_url", url)
    def create_note(self, title, body): self._do("create_note", title, body)

    def start_project(self, ref):
        self._do("start_project", ref)
        return {"ok": True, "steps": [{"what": "editor", "ok": True}], "warnings": ["Port 1 busy"]}

    def run(self, args, cwd, timeout, stop):
        self._do("run", tuple(args), cwd)
        return self.fail.get("exit", 0), "line1\nline2\n"

    def port_in_use(self, port):
        self.polls += 1
        return self.polls > self.open_after

    def sleep(self, seconds, stop):
        self.calls.append(("sleep", seconds))
        if stop.is_set():
            raise StopRun()


def run(steps, actions=None, stop=None):
    logs = []
    actions = actions or FakeActions()
    status = WorkflowRunner(actions).run(steps, stop or threading.Event(), lambda i, lv, m: logs.append((i, lv, m)))
    return status, logs, actions


# ---- validation
@pytest.mark.parametrize("steps,fragment", [
    ([{"type": "explode"}], "unknown type"),
    ([{"type": "wait"}], "missing 'seconds'"),
    ([{"type": "wait", "seconds": -1}], "invalid 'seconds'"),
    ([{"type": "wait", "seconds": 1, "bogus": 1}], "unknown field 'bogus'"),
    ([{"type": "open_url", "url": "javascript:alert(1)"}], "http(s)"),
    ([{"type": "open_url", "url": "file:///etc/passwd"}], "http(s)"),
    ([{"type": "run_command", "args": "ls -la"}], "list of strings"),
    ([{"type": "run_command", "args": ["sudo", "ls"]}], "privileges"),
    ([{"type": "check_port", "port": 99999}], "invalid 'port'"),
    ([{"type": "check_port", "port": 80, "expect": "maybe"}], "invalid 'expect'"),
    ([{"type": "create_note", "title": ""}], "invalid 'title'"),
    ([{"type": "wait", "seconds": 1, "continue_on_error": "yes"}], "continue_on_error"),
    (["nope"], "must be an object"), ([], "at least one"), ("x", "must be a list"),
])
def test_validation_rejects(steps, fragment):
    with pytest.raises(WorkflowError) as e:
        validate_steps(steps)
    assert fragment in str(e.value)


def test_validation_reports_every_error():
    with pytest.raises(WorkflowError) as e:
        validate_steps([{"type": "x"}, {"type": "wait"}])
    assert len(e.value.errors) == 2 and e.value.errors[1].startswith("Step 2")


def test_valid_example_from_spec():
    steps = [{"type": "start_project", "project": "my-app"}, {"type": "wait", "seconds": 2},
             {"type": "check_port", "port": 3000}, {"type": "open_url", "url": "http://localhost:3000"}]
    assert validate_steps(steps) == steps


# ---- runner
def test_runs_steps_in_order():
    steps = [{"type": "open_folder", "path": "/tmp"}, {"type": "open_url", "url": "https://a.dev"},
             {"type": "run_command", "args": ["echo", "hi"], "cwd": "/tmp"}, {"type": "wait", "seconds": 1},
             {"type": "create_note", "title": "Notes {date}"}, {"type": "start_project", "project": "x"}]
    status, logs, a = run(steps)
    assert status == "ok"
    assert [c[0] for c in a.calls] == ["open_folder", "open_url", "run", "sleep", "create_note", "start_project"]
    assert "{date}" not in a.calls[4][1]
    levels = [lv for _, lv, _ in logs]
    assert levels.count("ok") == 6 and "warn" in levels      # warning from start_project surfaced


def test_failed_step_stops_the_run():
    steps = [{"type": "open_folder", "path": "/x"}, {"type": "open_url", "url": "https://a.dev"}]
    status, logs, a = run(steps, FakeActions(fail={"open_folder": StepError("nope")}))
    assert status == "failed" and len(a.calls) == 1
    assert any("Couldn't do this step: nope" in m for _, _, m in logs)


def test_continue_on_error():
    steps = [{"type": "open_folder", "path": "/x", "continue_on_error": True},
             {"type": "open_url", "url": "https://a.dev"}]
    status, _, a = run(steps, FakeActions(fail={"open_folder": StepError("nope")}))
    assert status == "partial" and len(a.calls) == 2


def test_nonzero_exit_is_failure():
    status, logs, _ = run([{"type": "run_command", "args": ["false"]}], FakeActions(fail={"exit": 2}))
    assert status == "failed" and any("exit code 2" in m for _, _, m in logs)


def test_unexpected_exception_is_contained():
    status, logs, _ = run([{"type": "open_url", "url": "https://a.dev"}], FakeActions(fail={"open_url": RuntimeError("boom")}))
    assert status == "failed" and any("unexpected" in m for _, _, m in logs)


def test_invalid_workflow_never_runs():
    status, logs, a = run([{"type": "explode"}])
    assert status == "failed" and a.calls == [] and logs[0][1] == "error"


def test_check_port_waits_then_succeeds():
    status, _, a = run([{"type": "check_port", "port": 3000, "timeout": 10}], FakeActions(open_after=3))
    assert status == "ok" and a.polls == 4


def test_check_port_times_out():
    status, logs, _ = run([{"type": "check_port", "port": 3000, "timeout": 1}], FakeActions(open_after=10**6))
    assert status == "failed" and any("not open after" in m for _, _, m in logs)


def test_check_port_free():
    assert run([{"type": "check_port", "port": 1, "expect": "free"}], FakeActions(open_after=10**6))[0] == "ok"
    assert run([{"type": "check_port", "port": 1, "expect": "free"}], FakeActions(open_after=0))[0] == "failed"


def test_stop_before_and_during_run():
    stop = threading.Event()
    stop.set()
    status, _, a = run([{"type": "open_url", "url": "https://a.dev"}], stop=stop)
    assert status == "stopped" and a.calls == []
    stop2 = threading.Event()
    stop2.set()
    # a stop raised from inside a step also ends the run cleanly
    class Acts(FakeActions):
        def open_url(self, url): raise StopRun()
    assert run([{"type": "open_url", "url": "https://a.dev"}], Acts())[0] == "stopped"


# ---- real actions (safe commands only)
def test_real_run_captures_output_and_exit_code(tmp_path):
    a = SystemActions(None, None, None)
    code, out = a.run(["sh", "-c", "echo hello; exit 3"], str(tmp_path), 10, threading.Event())
    assert code == 3 and "hello" in out


def test_real_run_missing_command_and_cwd(tmp_path):
    a = SystemActions(None, None, None)
    with pytest.raises(StepError, match="not found"):
        a.run(["no-such-binary-xyz"], None, 5, threading.Event())
    with pytest.raises(StepError, match="does not exist"):
        a.run(["ls"], str(tmp_path / "nope"), 5, threading.Event())


def test_real_run_timeout_and_stop():
    a = SystemActions(None, None, None)
    with pytest.raises(StepError, match="Timed out"):
        a.run(["sleep", "10"], None, 0.4, threading.Event())
    stop = threading.Event()
    threading.Timer(0.3, stop.set).start()
    t0 = time.time()
    with pytest.raises(StopRun):
        a.run(["sleep", "10"], None, 30, stop)
    assert time.time() - t0 < 5


# ---- store + service
def test_builtins_seeded_once_and_protected():
    db = Database(":memory:")
    store = WorkflowStore(db)
    WorkflowStore(db)  # re-seeding is idempotent
    names = [w["name"] for w in store.list()]
    assert names.count("Start my coding session") == 1 and "Prepare for a meeting" in names
    builtin = next(w for w in store.list() if w["builtin"])
    for w in store.list():
        validate_steps(w["steps"])  # shipped steps are valid
    with pytest.raises(WorkflowError, match="but not deleted"):
        store.delete(builtin["id"])


def test_store_save_validates_and_updates():
    store = WorkflowStore(Database(":memory:"))
    with pytest.raises(WorkflowError):
        store.save("bad", "", [{"type": "nope"}])
    wid = store.save("mine", "d", [{"type": "wait", "seconds": 1}])
    store.save("mine2", "d", [{"type": "wait", "seconds": 2}], wid)
    assert store.get(wid)["name"] == "mine2" and store.get(wid)["steps"][0]["seconds"] == 2
    store.delete(wid)
    assert store.get(wid) is None


def test_service_runs_in_background_and_reports_log():
    store = WorkflowStore(Database(":memory:"))
    wid = store.save("w", "", [{"type": "open_url", "url": "https://a.dev"}, {"type": "wait", "seconds": 1}])
    svc = WorkflowService(store, WorkflowRunner(FakeActions()))
    rid = svc.start(wid)
    for _ in range(100):
        st = svc.status(rid)
        if st["status"] != "running":
            break
        time.sleep(0.02)
    assert st["status"] == "ok" and st["total"] >= 4
    assert svc.status(rid, since=st["total"])["log"] == []
    with pytest.raises(WorkflowError):
        svc.start(9999)


def test_service_stop_and_no_double_run():
    store = WorkflowStore(Database(":memory:"))
    wid = store.save("w", "", [{"type": "wait", "seconds": 1}])

    class Slow(FakeActions):
        def sleep(self, seconds, stop):
            for _ in range(500):
                if stop.is_set():
                    raise StopRun()
                time.sleep(0.01)

    svc = WorkflowService(store, WorkflowRunner(Slow()))
    rid = svc.start(wid)
    with pytest.raises(WorkflowError, match="already running"):
        svc.start(wid)
    svc.stop(rid)
    for _ in range(100):
        if svc.status(rid)["status"] != "running":
            break
        time.sleep(0.02)
    assert svc.status(rid)["status"] == "stopped"


# ---- plain-language layer
from core.workflows import BUILTINS, TEMPLATES, sentence


def test_every_step_type_has_a_plain_sentence():
    cases = {
        "open_url": ({"type": "open_url", "url": "https://a.dev"}, "Open https://a.dev in your browser"),
        "open_folder": ({"type": "open_folder", "path": "~/Docs"}, "Open the folder ~/Docs"),
        "start_project": ({"type": "start_project", "project": "shop"}, "Start your project “shop”"),
        "wait1": ({"type": "wait", "seconds": 1}, "Wait 1 second"), "wait2": ({"type": "wait", "seconds": 2.5}, "Wait 2.5 seconds"),
        "port": ({"type": "check_port", "port": 3000}, "Wait until port 3000 on this computer is ready"),
        "free": ({"type": "check_port", "port": 80, "expect": "free"}, "Wait until port 80 on this computer is free"),
        "note": ({"type": "create_note", "title": "T"}, "Create the note “T”"),
        "cmd": ({"type": "run_command", "args": ["npm", "run", "build"]}, "Run: npm run build"),
    }
    for step, text in cases.values():
        assert sentence(step) == text
    assert set(SPECS) == {s["type"] for s, _ in cases.values()}      # nothing added without a plain sentence


def test_recipes_are_valid_once_filled_in_and_the_blank_is_flagged():
    assert len(TEMPLATES) >= 4 and len({t["id"] for t in TEMPLATES}) == len(TEMPLATES)
    for t in TEMPLATES:
        assert t["name"] and t["about"] and t["steps"] and isinstance(t["needs"], str)
        steps = [dict(s, project="shop") if s["type"] == "start_project" else dict(s) for s in t["steps"]]
        validate_steps(steps)
    project = next(t for t in TEMPLATES if t["id"] == "project")
    with pytest.raises(WorkflowError, match="invalid 'project'"):      # cannot be saved until a project is chosen
        validate_steps(project["steps"])


def test_log_uses_friendly_wording():
    status, logs, _ = run([{"type": "wait", "seconds": 2}, {"type": "open_url", "url": "https://a.dev"}])
    msgs = [m for _, _, m in logs]
    assert msgs[0] == "Step 1 of 2: Wait 2 seconds" and "Done" in msgs and "Step 2 of 2: Open https://a.dev in your browser" in msgs
    assert status == "ok"


def test_builtin_descriptions_refresh_but_user_steps_are_kept():
    db = Database(":memory:")
    store = WorkflowStore(db)
    wf = next(w for w in store.list() if w["name"] == "Start my coding session")
    db.execute("UPDATE workflows SET description='old wording', steps_json=? WHERE id=?", (json.dumps([{"type": "wait", "seconds": 9}]), wf["id"]))
    store2 = WorkflowStore(db)                      # next app start
    again = store2.get(wf["id"])
    assert again["description"] == dict((n, d) for n, d, _ in BUILTINS)["Start my coding session"] and again["steps"] == [{"type": "wait", "seconds": 9}]


def test_api_exposes_recipes():
    from core.api import build_dispatcher

    class Sec:
        backend_name = "fake"
        get = lambda s, n: None; has = lambda s, n: False; set = lambda *a: None; delete = lambda *a: None
    r = build_dispatcher(Database(":memory:"), secrets=Sec()).call("workflows.templates", {})
    assert r["ok"] and r["data"][0]["steps"]
