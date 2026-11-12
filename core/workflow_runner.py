"""Runs validated workflows step by step with logging and a stop switch."""
import os
import signal
import subprocess
import threading
import time
from datetime import date

from core import system
from core.system import CommandError
from core.workflows import WorkflowError, sentence, validate_steps


class StepError(Exception):
    pass


class StopRun(Exception):
    pass


class SystemActions:
    """Real side effects. Tests swap this for a fake with the same methods."""

    def __init__(self, projects, launcher, notes):
        self._projects, self._launcher, self._notes = projects, launcher, notes

    def open_folder(self, path):
        path = os.path.expanduser(path)
        if not os.path.isdir(path):
            raise StepError(f"Folder does not exist: {path}")
        system.open_path(path)

    def open_url(self, url):
        system.open_path(url)

    def port_in_use(self, port):
        return system.port_in_use(port)

    def sleep(self, seconds, stop):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            if stop.is_set():
                raise StopRun()
            time.sleep(min(0.1, max(0, end - time.monotonic())))

    def run(self, args, cwd, timeout, stop):
        """Run argv (no shell). Returns (exit_code, output_tail)."""
        cwd = os.path.expanduser(cwd) if cwd else None
        if cwd and not os.path.isdir(cwd):
            raise StepError(f"Working directory does not exist: {cwd}")
        try:
            p = subprocess.Popen(args, cwd=cwd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                 stderr=subprocess.STDOUT, text=True, errors="replace", start_new_session=True)
        except FileNotFoundError:
            raise StepError(f"Command not found: {args[0]}")
        except OSError as e:
            raise StepError(f"Could not start {args[0]}: {e.strerror or e}")
        deadline = time.monotonic() + timeout
        out = ""
        while True:
            try:
                out, _ = p.communicate(timeout=0.2)
                return p.returncode, out
            except subprocess.TimeoutExpired:
                if stop.is_set() or time.monotonic() > deadline:
                    self._kill(p)
                    if stop.is_set():
                        raise StopRun()
                    raise StepError(f"Timed out after {timeout:g}s")

    @staticmethod
    def _kill(p):
        try:
            os.killpg(p.pid, signal.SIGTERM)
            p.wait(timeout=3)
        except (ProcessLookupError, subprocess.TimeoutExpired):
            try:
                os.killpg(p.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass

    def start_project(self, ref):
        project = self._projects.find(ref)
        if not project:
            raise StepError(f"Project {ref!r} not found")
        return self._launcher.start(project)

    def create_note(self, title, body):
        self._notes.create(title, body)


def describe(step: dict) -> str:
    return step.get("label") or sentence(step)


class WorkflowRunner:
    def __init__(self, actions):
        self.a = actions

    def run(self, steps, stop: threading.Event, log) -> str:
        """log(step_index_or_None, level, message). Returns ok|partial|failed|stopped."""
        try:
            steps = validate_steps(steps)
        except WorkflowError as e:
            for msg in e.errors:
                log(None, "error", msg)
            return "failed"
        failures = 0
        for i, step in enumerate(steps):
            if stop.is_set():
                log(i, "warn", "Stopped")
                return "stopped"
            log(i, "info", f"Step {i + 1} of {len(steps)}: {describe(step)}")
            try:
                self._exec(i, step, stop, log)
                log(i, "ok", "Done")
            except StopRun:
                log(i, "warn", "Stopped")
                return "stopped"
            except (StepError, CommandError) as e:
                failures += 1
                log(i, "error", f"Couldn't do this step: {e}")
                if not step.get("continue_on_error"):
                    return "failed"
            except Exception as e:  # never crash the worker thread
                failures += 1
                log(i, "error", f"Something unexpected went wrong: {e}")
                if not step.get("continue_on_error"):
                    return "failed"
        return "partial" if failures else "ok"

    def _exec(self, i, s, stop, log):
        a, t = self.a, s["type"]
        if t == "open_folder":
            a.open_folder(s["path"])
        elif t == "open_url":
            a.open_url(s["url"])
        elif t == "wait":
            a.sleep(float(s["seconds"]), stop)
        elif t == "create_note":
            a.create_note(s["title"].replace("{date}", date.today().isoformat()), s.get("body", ""))
        elif t == "run_command":
            code, out = a.run(s["args"], s.get("cwd"), float(s.get("timeout", 300)), stop)
            for line in out.strip().splitlines()[-15:]:
                log(i, "info", f"  {line}")
            if code != 0:
                raise StepError(f"exit code {code}")
        elif t == "check_port":
            self._check_port(s, stop)
        elif t == "start_project":
            res = a.start_project(s["project"])
            for w in res.get("warnings", []):
                log(i, "warn", w)
            bad = [x for x in res["steps"] if not x["ok"]]
            if bad:
                raise StepError("; ".join(f"{x['what']}: {x['error']}" for x in bad))

    def _check_port(self, s, stop):
        a, port = self.a, s["port"]
        if s.get("expect", "open") == "free":
            if a.port_in_use(port):
                raise StepError(f"port {port} is in use")
            return
        timeout, waited = float(s.get("timeout", 15)), 0.0
        while not a.port_in_use(port):
            if waited >= timeout:
                raise StepError(f"port {port} not open after {timeout:g}s")
            a.sleep(0.5, stop)
            waited += 0.5


class WorkflowService:
    """Tracks background runs so the UI can poll their live log."""

    MAX_LOG = 500

    def __init__(self, store, runner):
        self._store, self._runner = store, runner
        self._runs, self._lock, self._next, self.latest = {}, threading.Lock(), 1, None

    def start(self, wf_id: int) -> int:
        wf = self._store.get(wf_id)
        if not wf:
            raise WorkflowError("Workflow not found")
        with self._lock:
            if any(r["status"] == "running" and r["workflowId"] == wf_id for r in self._runs.values()):
                raise WorkflowError("This workflow is already running")
            run_id, self._next = self._next, self._next + 1
            run = {"runId": run_id, "workflowId": wf_id, "name": wf["name"], "status": "running",
                   "log": [], "stop": threading.Event()}
            self._runs[run_id], self.latest = run, run_id

        def log(idx, level, msg):
            run["log"].append({"t": time.strftime("%H:%M:%S"), "step": idx, "level": level, "message": msg})
            del run["log"][:-self.MAX_LOG]

        def work():
            try:
                run["status"] = self._runner.run(wf["steps"], run["stop"], log)
            except Exception as e:
                log(None, "error", f"crashed: {e}")
                run["status"] = "failed"

        threading.Thread(target=work, daemon=True, name=f"workflow-{run_id}").start()
        return run_id

    def status(self, run_id: int, since: int = 0) -> dict:
        r = self._runs.get(run_id)
        if not r:
            raise WorkflowError("Run not found")
        return {"runId": run_id, "workflowId": r["workflowId"], "name": r["name"], "status": r["status"],
                "log": r["log"][since:], "total": len(r["log"])}

    def stop(self, run_id: int) -> None:
        r = self._runs.get(run_id)
        if r:
            r["stop"].set()
