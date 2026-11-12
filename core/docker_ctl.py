"""Docker control for the Docker page: containers, images, usage, stats, logs, details and actions.
Runs the `docker` CLI as YOU (no root), with fixed verbs only; ids/names are validated and passed after `--`.
It removes Docker objects (containers/images) only when you click, never files on your disk."""
import json
import os
import re
import shlex
import shutil
import subprocess
import threading

from core import system
from core.docker_info import _find_docker, classify_error
from core.system import CommandError

CONTAINER_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$")
IMAGE_REF = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:/@+-]{0,255}$")
CONTAINER_VERBS = {"start": [], "stop": ["-t", "10"], "restart": ["-t", "10"], "kill": [], "pause": [], "unpause": [], "rm": []}
MAX_LOG = 200_000
DONE = {"start": "Started", "stop": "Stopped", "restart": "Restarted", "kill": "Killed", "pause": "Paused", "unpause": "Unpaused",
        "rm": "Removed", "rmi": "Image removed"}
FRIENDLY = (
    ("no such container", "That container no longer exists."),
    ("no such image", "That image no longer exists."),
    ("container is running", "It is still running. Stop it first, or use Force remove."),
    ("is using its referenced image", "A container still uses this image. Remove that container first, or use Force remove."),
    ("is being used by", "It is still in use by a container. Remove that container first, or use Force remove."),
    ("is not running", "That container is not running."),
    ("already paused", "It is already paused."),
    ("is not paused", "It is not paused."),
    ("permission denied", "Docker refused: your user can't access it (is it in the 'docker' group?)."),
    ("cannot connect", "Docker is not running."),
    ("failed to connect to the docker api", "Docker is not running."),
)


USER_NAME = re.compile(r"^[a-z_][a-z0-9_-]{0,31}$")
# Runs as root via pkexec with the username as $1 (validated, never from the UI): start Docker at boot and now, let the user use it.
FIX_SCRIPT = ('PATH=/usr/sbin:/usr/bin:/sbin:/bin; systemctl enable --now docker.service && '
              'getent group docker >/dev/null && usermod -aG docker "$1"')


class DockerError(CommandError):
    """Message is safe to show to the user."""


def friendly(stderr: str) -> str:
    low = (stderr or "").lower()
    for needle, msg in FRIENDLY:
        if needle in low:
            return msg
    line = next((ln for ln in (stderr or "").splitlines() if ln.strip()), "Docker reported an error.")
    return line.replace("Error response from daemon: ", "").strip()[:240]


def _labels(s: str) -> dict:
    out = {}
    for part in (s or "").split(","):
        k, _, v = part.partition("=")
        if k:
            out[k] = v
    return out


def _percent(s) -> float:
    try:
        return float(str(s).rstrip("%"))
    except ValueError:
        return 0.0


def parse_container(c: dict) -> dict:
    labels = _labels(c.get("Labels", ""))
    status = c.get("Status", "")
    health = "unhealthy" if "(unhealthy)" in status else "healthy" if "(healthy)" in status else \
        "starting" if "health: starting" in status else ""
    return {"id": str(c.get("ID", ""))[:12], "name": str(c.get("Names", "")).split(",")[0], "image": c.get("Image", ""),
            "state": c.get("State", ""), "status": status, "ports": c.get("Ports", ""), "health": health,
            "project": labels.get("com.docker.compose.project", ""), "service": labels.get("com.docker.compose.service", ""),
            "configFiles": [f for f in labels.get("com.docker.compose.project.config_files", "").split(";") if f],
            "created": c.get("CreatedAt", ""), "ranFor": c.get("RunningFor", "")}


def parse_image(i: dict) -> dict:
    used = str(i.get("Containers", "0"))
    return {"id": str(i.get("ID", "")).removeprefix("sha256:")[:12], "repo": i.get("Repository", ""), "tag": i.get("Tag", ""),
            "size": i.get("Size", ""), "created": i.get("CreatedSince", ""), "usedBy": int(used) if used.isdigit() else 0,
            "dangling": i.get("Repository") == "<none>"}


def compose_service_names(path: str) -> list:
    """Service names declared under the top-level `services:` key of a compose file (indentation scan, no YAML dependency)."""
    try:
        with open(path, encoding="utf-8") as f:
            lines = f.read().splitlines()
    except OSError:
        return []
    names, in_services, indent = [], False, None
    for raw in lines:
        line = raw.split(" #", 1)[0].rstrip() if not raw.lstrip().startswith("#") else ""
        if not line.strip():
            continue
        depth = len(line) - len(line.lstrip())
        if depth == 0:
            in_services = line.split(":", 1)[0].strip() == "services" and line.rstrip().endswith(":")
            indent = None
            continue
        if not in_services:
            continue
        if indent is None:
            indent = depth
        if depth == indent and ":" in line:
            key = line.strip().split(":", 1)[0].strip().strip("'\"")
            if key and key not in names:
                names.append(key)
    return names


def build_services(containers: list, read_names=compose_service_names) -> list:
    """Every Compose service we can see: declared in a project's compose files and/or backed by a container.
    Rows: {project, service, state, containers[ids], declared}; `state` is the best container state or 'not created'."""
    projects = {}
    for c in containers:
        if c["project"]:
            projects.setdefault(c["project"], []).append(c)
    out = []
    for project, cs in projects.items():
        files = list(dict.fromkeys(f for c in cs for f in c.get("configFiles", [])))
        declared = list(dict.fromkeys(n for f in files for n in read_names(f)))
        by_service = {}
        for c in cs:
            by_service.setdefault(c["service"] or c["name"], []).append(c)
        for name in list(dict.fromkeys(declared + list(by_service))):
            members = by_service.get(name, [])
            running = any(m["state"] == "running" for m in members)
            state = "running" if running else members[0]["state"] if members else "not created"
            out.append({"project": project, "service": name, "state": state, "containers": [m["id"] for m in members],
                        "declared": name in declared})
    out.sort(key=lambda r: (r["project"], r["state"] != "running", r["service"]))
    return out


def _jsonl(text: str) -> list:
    out = []
    for line in text.splitlines():
        try:
            out.append(json.loads(line))
        except ValueError:
            pass
    return out


class DockerCtl:
    def __init__(self, run=subprocess.run, find=_find_docker, spawn=system.spawn, settings=None, user=None, which=shutil.which):
        self._run, self._find, self._spawn, self._settings, self._which = run, find, spawn, settings, which
        self._user = user
        self._job = {"state": "idle", "message": ""}
        self._lock = threading.Lock()

    def _docker(self, *args, timeout=30):
        exe = self._find()
        if not exe:
            raise DockerError("Docker isn't installed (or isn't on PATH).")
        try:
            r = self._run([exe, *args], capture_output=True, text=True, timeout=timeout)
            if r.returncode != 0 and "permission denied" in (r.stderr or "").lower() and self._which("sg"):
                # Added to the docker group but not logged in again yet: run it with the group applied
                r2 = self._run(["sg", "docker", "-c", shlex.join([exe, *args])], capture_output=True, text=True, timeout=timeout)
                if r2.returncode == 0 or "permission denied" not in (r2.stderr or "").lower():
                    return r2
            return r
        except FileNotFoundError:
            raise DockerError("Docker isn't installed (or isn't on PATH).")
        except subprocess.TimeoutExpired:
            raise DockerError("Docker didn't answer in time.")

    @staticmethod
    def _check_container(ident):
        if not isinstance(ident, str) or not CONTAINER_ID.match(ident):
            raise DockerError("Invalid container name")
        return ident

    # ---- read
    def overview(self) -> dict:
        try:
            ps = self._docker("ps", "-a", "--format", "{{json .}}")
        except DockerError as e:
            return {"status": "missing" if "installed" in str(e) else "error", "message": str(e), "containers": [], "images": [], "usage": [], "services": []}
        if ps.returncode != 0:
            status, message = classify_error(ps.stderr)
            return {"status": status, "message": message, "containers": [], "images": [], "usage": [], "services": []}
        containers = [parse_container(c) for c in _jsonl(ps.stdout)]
        containers.sort(key=lambda c: (c["state"] != "running", c["project"], c["name"]))
        img = self._docker("images", "--format", "{{json .}}")
        images = sorted((parse_image(i) for i in _jsonl(img.stdout)), key=lambda i: (i["repo"], i["tag"])) if img.returncode == 0 else []
        df = self._docker("system", "df", "--format", "{{json .}}", timeout=20)
        usage = [{"type": r.get("Type", ""), "total": r.get("TotalCount", ""), "active": r.get("Active", ""), "size": r.get("Size", ""),
                  "reclaimable": r.get("Reclaimable", "")} for r in _jsonl(df.stdout)] if df.returncode == 0 else []
        running = sum(1 for c in containers if c["state"] == "running")
        return {"status": "ok", "message": f"{running} running, {len(containers) - running} stopped", "containers": containers,
                "images": images, "usage": usage, "services": build_services(containers)}

    def stats(self) -> dict:
        r = self._docker("stats", "--no-stream", "--format", "{{json .}}", timeout=25)
        if r.returncode != 0:
            return {}
        return {str(s.get("ID", ""))[:12]: {"cpu": _percent(s.get("CPUPerc")), "memPct": _percent(s.get("MemPerc")),
                                          "mem": str(s.get("MemUsage", "")).split(" / ")[0], "net": s.get("NetIO", ""),
                                          "block": s.get("BlockIO", ""), "pids": s.get("PIDs", "")} for s in _jsonl(r.stdout)}

    def logs(self, ident: str, tail: int = 200) -> dict:
        self._check_container(ident)
        tail = max(10, min(int(tail), 2000))
        r = self._docker("logs", "--tail", str(tail), "-t", "--", ident)
        if r.returncode != 0:
            raise DockerError(friendly(r.stderr))
        text = (r.stdout or "") + (r.stderr or "")        # docker logs replays the container's stderr on stderr
        return {"text": text[-MAX_LOG:], "truncated": len(text) > MAX_LOG}

    def inspect(self, ident: str) -> dict:
        self._check_container(ident)
        r = self._docker("inspect", "--", ident)
        if r.returncode != 0:
            raise DockerError(friendly(r.stderr))
        try:
            d = json.loads(r.stdout)[0]
        except (ValueError, IndexError, TypeError, KeyError):
            raise DockerError("Couldn't read this container's details (it may have just been removed).")
        cfg, st, net = d.get("Config", {}), d.get("State", {}), d.get("NetworkSettings", {})
        ports = [{"container": k, "host": ", ".join(f"{b['HostIp'] or '0.0.0.0'}:{b['HostPort']}" for b in v)} for k, v in (net.get("Ports") or {}).items() if v]
        return {
            "name": d.get("Name", "").lstrip("/"), "image": cfg.get("Image", ""), "created": d.get("Created", ""),
            "command": " ".join((cfg.get("Entrypoint") or []) + (cfg.get("Cmd") or [])), "workdir": cfg.get("WorkingDir", ""),
            "state": st.get("Status", ""), "startedAt": st.get("StartedAt", ""), "exitCode": st.get("ExitCode", 0),
            "health": (st.get("Health") or {}).get("Status", ""), "restartPolicy": (d.get("HostConfig", {}).get("RestartPolicy") or {}).get("Name", ""),
            "restarts": d.get("RestartCount", 0), "ports": ports,
            "networks": [{"name": k, "ip": v.get("IPAddress", "")} for k, v in (net.get("Networks") or {}).items()],
            "mounts": [{"type": m.get("Type", ""), "source": m.get("Name") or m.get("Source", ""), "target": m.get("Destination", ""),
                        "rw": bool(m.get("RW", True))} for m in d.get("Mounts", [])],
            "envNames": sorted(e.split("=", 1)[0] for e in cfg.get("Env") or []),    # names only: values can hold secrets
        }

    # ---- fixing access (daemon stopped / not in the docker group)
    def fix_status(self) -> dict:
        return dict(self._job)

    def fix_access(self) -> dict:
        """Start the Docker service and add the current user to the docker group, behind the system's admin-password prompt."""
        user = self._user if self._user is not None else os.environ.get("USER", "")
        if not USER_NAME.match(user) or user == "root":
            raise DockerError("NOVA can't tell which user to give Docker access to. Run: sudo usermod -aG docker $USER")
        if not self._which("pkexec"):
            raise DockerError("NOVA can't ask for your password here. In a terminal run: sudo systemctl enable --now docker && sudo usermod -aG docker $USER")
        if not self._lock.acquire(blocking=False):
            raise DockerError("This is already running")
        self._job = {"state": "running", "message": "Approve the password prompt…"}
        threading.Thread(target=self._do_fix, args=(user,), daemon=True, name="nova-docker-fix").start()
        return self.fix_status()

    def _do_fix(self, user: str) -> None:
        try:
            r = self._run(["pkexec", "/bin/sh", "-c", FIX_SCRIPT, "nova", user], stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=300)
            if r.returncode in (126, 127):
                self._job = {"state": "failed", "message": "The password prompt was cancelled."}
            elif r.returncode != 0:
                tail = (r.stderr or r.stdout or "").strip().splitlines()[-1:] or [""]
                self._job = {"state": "failed", "message": f"Couldn't finish (code {r.returncode}). {tail[0][:160]}"}
            else:
                self._job = {"state": "done", "message": "Docker is started and your account was added to the docker group."}
        except subprocess.TimeoutExpired:
            self._job = {"state": "failed", "message": "That took too long and was stopped."}
        except OSError as e:
            self._job = {"state": "failed", "message": f"Could not start the prompt: {e.strerror}"}
        finally:
            self._lock.release()

    # ---- actions
    def action(self, kind: str, ident: str, force: bool = False) -> dict:
        if kind == "rmi":
            if not isinstance(ident, str) or not IMAGE_REF.match(ident):
                raise DockerError("Invalid image name")
            args = ["rmi", *(["-f"] if force else []), "--", ident]
        elif kind in CONTAINER_VERBS:
            self._check_container(ident)
            flags = ["-f"] if kind == "rm" and force else CONTAINER_VERBS[kind]
            args = [kind, *flags, "--", ident]
        else:
            raise DockerError("Unsupported action")
        r = self._docker(*args, timeout=60)
        if r.returncode != 0:
            raise DockerError(friendly(r.stderr))
        return {"ok": True, "message": DONE[kind]}

    def prune(self, what: str) -> dict:
        cmd = {"containers": ["container", "prune", "-f"], "images": ["image", "prune", "-f"]}.get(what)
        if not cmd:
            raise DockerError("Unsupported cleanup")
        r = self._docker(*cmd, timeout=120)
        if r.returncode != 0:
            raise DockerError(friendly(r.stderr))
        m = re.search(r"Total reclaimed space:\s*(.+)", r.stdout or "")
        return {"ok": True, "message": f"Cleaned up. Freed {m.group(1).strip()}." if m else "Cleaned up."}

    def shell(self, ident: str) -> None:
        """Open an interactive shell inside a running container in your terminal."""
        self._check_container(ident)
        from core.projects import terminal_argv
        exe = self._find()
        if not exe:
            raise DockerError("Docker isn't installed (or isn't on PATH).")
        term = self._settings.get("terminal_cmd") if self._settings else "konsole"
        argv = [exe, "exec", "-it", ident, "sh", "-c", "command -v bash >/dev/null 2>&1 && exec bash || exec sh"]
        self._spawn(terminal_argv(term, os.path.expanduser("~"), argv), os.path.expanduser("~"))
