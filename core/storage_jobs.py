"""Runs cleanups in the background: user-level actions here, root-only ones through the
root-owned helper via pkexec. The UI polls job status for a live log."""
import json
import os
import shutil
import stat
import subprocess
import threading
import time

from core.storage import USER_ACTIONS, UserCleaner, human

HELPER = "/usr/lib/nova/nova-helper"  # fixed path, never taken from the UI or environment
SYSTEM_PATH = "/usr/sbin:/usr/bin:/sbin:/bin:/snap/bin"
# id: (label, hint, what it removes when that deserves a warning, program that must exist for it to be offered)
ROOT_ACTIONS = {
    "apt_cache": ("APT package cache", "Downloaded .deb files (apt-get clean).", "", "apt-get"),
    "zypper_cache": ("Zypper download cache", "Downloaded packages; fetched again when needed.", "", "zypper"),
    "journal": ("System journal", "Keeps the last 7 days / 500 MB of logs.", "", "journalctl"),
    "crash_logs": ("Crash dumps + old logs", "Core dumps, crash reports and rotated log archives.", "", None),
    "snap": ("Snap old revisions + cache", "Disabled snap revisions and the download cache.", "", "snap"),
    "docker_build": ("Docker build cache", "Containers, volumes and tagged images are NOT touched.", "", "docker"),
    "docker_images": ("Docker dangling images", "Untagged images only.", "", "docker"),
    "snapper": ("Btrfs snapshots (apply retention)", "Uses your configured snapper limits; recent rollback points stay.", "removes old snapshots", "snapper"),
    "apt_autoremove": ("APT autoremove", "Removes unused dependencies / old kernels. Review first.", "removes packages", "apt-get"),
    "zypper_kernels": ("Old kernels (zypper purge-kernels)", "Keeps the running and the newest kernel.", "removes packages", "zypper"),
}
USER_PROGRAMS = {"flatpak": "flatpak"}


class StorageError(ValueError):
    """Message is safe to show to the user."""


def catalog(which=lambda program: shutil.which(program, path=SYSTEM_PATH) is not None) -> list:
    """The cleanups that make sense on THIS computer: each one only appears when the program it relies on is installed."""
    rows = [{"id": k, "label": v[0], "hint": v[1], "root": False, "risky": False, "riskNote": ""}
            for k, v in USER_ACTIONS.items() if k not in USER_PROGRAMS or which(USER_PROGRAMS[k])]
    rows += [{"id": k, "label": v[0], "hint": v[1], "root": True, "risky": bool(v[2]), "riskNote": v[2]}
             for k, v in ROOT_ACTIONS.items() if v[3] is None or which(v[3])]
    return rows


def helper_problem(path=HELPER, polkit="/usr/share/polkit-1/actions/io.nova.helper.policy"):
    """None if the helper is installed safely, else a user-facing explanation."""
    try:
        st = os.stat(path)
    except OSError:
        return "Admin helper is not installed. Run once:  sudo ./helper/install.sh"
    if st.st_uid != 0 or st.st_mode & (stat.S_IWGRP | stat.S_IWOTH):
        return "Admin helper has unsafe permissions (must be root-owned and not writable by others)."
    if not os.path.isfile(polkit):
        return "Polkit policy is missing. Run:  sudo ./helper/install.sh"
    return None


class HelperClient:
    def __init__(self, popen=subprocess.Popen, path=HELPER, problem=helper_problem):
        self._popen, self._path, self._problem = popen, path, problem

    def problem(self):
        return self._problem()

    def run(self, args: list, on_event, stop: threading.Event) -> int:
        """Run `pkexec helper args`; calls on_event(dict) per JSON line. Returns exit code."""
        problem = self._problem()
        if problem:
            raise StorageError(problem)
        p = self._popen(["pkexec", self._path, *args], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                        stdin=subprocess.DEVNULL, text=True)
        for line in p.stdout:
            try:
                on_event(json.loads(line))
            except ValueError:
                pass
            if stop.is_set():
                p.terminate()
                break
        p.wait()
        if p.returncode in (126, 127) and not stop.is_set():
            raise StorageError("Authentication was cancelled or denied")
        return p.returncode


class StorageService:
    MAX_LOG = 300

    def __init__(self, user: UserCleaner, helper: HelperClient):
        self.user, self.helper = user, helper
        self._jobs, self._lock, self._next, self.latest = {}, threading.Lock(), 1, None

    def start(self, kind: str, actions=(), dry=False, deep=False) -> int:
        actions = list(dict.fromkeys(actions))
        known = {**USER_ACTIONS, **ROOT_ACTIONS}
        if kind == "clean" and (not actions or any(a not in known for a in actions)):
            raise StorageError("Choose what to clean")
        if kind not in ("scan", "clean"):
            raise StorageError("Unknown job")
        with self._lock:
            if any(j["status"] == "running" for j in self._jobs.values()):
                raise StorageError("Another storage job is still running")
            jid, self._next = self._next, self._next + 1
            job = {"jobId": jid, "kind": kind, "dry": dry, "status": "running", "log": [], "result": {},
                   "stop": threading.Event(), "freed": 0}
            self._jobs[jid], self.latest = job, jid
        threading.Thread(target=self._work, args=(job, actions, dry, deep), daemon=True, name=f"storage-{jid}").start()
        return jid

    def _log(self, job, level, msg):
        job["log"].append({"t": time.strftime("%H:%M:%S"), "level": level, "message": msg})
        del job["log"][:-self.MAX_LOG]

    def _work(self, job, actions, dry, deep):
        try:
            if job["kind"] == "scan":
                self._scan(job)
            else:
                self._clean(job, actions, dry, deep)
            if job["status"] == "running":
                job["status"] = "ok"
        except StorageError as e:
            self._log(job, "error", str(e))
            job["status"] = "failed"
        except Exception as e:  # noqa: BLE001
            self._log(job, "error", f"Unexpected error: {e}")
            job["status"] = "failed"

    def _scan(self, job):
        self._log(job, "info", "Measuring your user-level folders…")
        job["result"]["sizes"] = self.user.sizes()
        root_sizes = {}
        problem = self.helper.problem()
        if problem is None:
            self._log(job, "info", "Asking for admin access to measure system folders…")
            def on_event(e):
                if e.get("event") == "scan":
                    root_sizes.update(e["sizes"])
                    job["result"].update(autoremove=e.get("autoremove", []), rootNotes=e.get("notes", {}), health=e.get("health", {}))
            self.helper.run(["scan"], on_event, job["stop"])
        else:
            self._log(job, "warn", problem)
        job["result"]["rootSizes"] = root_sizes
        self._log(job, "ok", "Scan finished")

    def _clean(self, job, actions, dry, deep):
        verb = "Preview" if dry else "Cleaning"
        freed = 0
        for a in [x for x in actions if x in USER_ACTIONS]:
            if job["stop"].is_set():
                job["status"] = "stopped"
                return
            self._log(job, "info", f"{verb}: {USER_ACTIONS[a][0]}")
            r = self.user.clean(a, dry)
            freed += r["freed"]
            self._log(job, "ok" if r["status"] != "failed" else "error", f"{r['message']} ({human(r['freed'])})")
        root = [x for x in actions if x in ROOT_ACTIONS]
        if root:
            self._log(job, "info", "Admin access is needed for system cleanups…")
            args = ["clean"] + (["--dry-run"] if dry else []) + (["--deep"] if deep else []) + root

            def on_event(e):
                nonlocal freed
                if e.get("event") == "start":
                    self._log(job, "info", f"{verb}: {ROOT_ACTIONS.get(e['action'], (e['action'],))[0]}")
                elif e.get("event") == "done":
                    lvl = "ok" if e["status"] in ("ok", "skipped") else "error"
                    self._log(job, lvl, f"{e['message']}" + (" (skipped)" if e["status"] == "skipped" else ""))
                elif e.get("event") == "finished":
                    freed += e.get("freed", 0)
                elif e.get("event") == "error":
                    self._log(job, "error", e.get("message", "helper error"))
            rc = self.helper.run(args, on_event, job["stop"])
            if rc not in (0, -15) and not job["stop"].is_set():
                raise StorageError("The admin helper reported a problem")
        job["freed"] = freed
        self._log(job, "ok", ("Would free about " if dry else "Done. Freed about ") + human(freed))
        if job["stop"].is_set():
            job["status"] = "stopped"

    def status(self, job_id=None, since=0) -> dict:
        jid = job_id if job_id is not None else self.latest
        j = self._jobs.get(jid)
        if not j:
            raise StorageError("No such job")
        return {"jobId": jid, "kind": j["kind"], "dry": j["dry"], "status": j["status"], "freed": j["freed"],
                "log": j["log"][since:], "total": len(j["log"]), "result": j["result"]}

    def stop(self, job_id: int) -> None:
        j = self._jobs.get(job_id)
        if j:
            j["stop"].set()
