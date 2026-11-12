"""`docker ps` wrapper with friendly status messages. Read-only; never touches Docker config."""
import json
import shlex
import shutil
import subprocess

FALLBACKS = ("/snap/bin/docker", "/usr/bin/docker", "/usr/local/bin/docker")


def _find_docker():
    found = shutil.which("docker")
    if found:
        return found
    import os
    return next((p for p in FALLBACKS if os.access(p, os.X_OK)), None)


def classify_error(stderr: str):
    """(status, friendly message) for a failing docker command."""
    err = (stderr or "").lower()
    if "permission denied" in err:
        return "permission", "Docker is installed, but your user can't access it (is it in the 'docker' group?)."
    if any(k in err for k in ("cannot connect", "is the docker daemon running", "failed to connect to the docker api", "docker.sock: connect: no such file")):
        return "stopped", "Docker is installed but not running."
    return "error", "Docker returned an error."


def docker_ps(run=subprocess.run, find=_find_docker) -> dict:
    """Returns {status: ok|missing|stopped|permission|error, message, containers[]}."""
    exe = find()
    if not exe:
        return {"status": "missing", "message": "Docker isn't installed (or isn't on PATH).", "containers": []}
    try:
        r = run([exe, "ps", "--format", "{{json .}}"], capture_output=True, text=True, timeout=5)
    except FileNotFoundError:
        return {"status": "missing", "message": "Docker isn't installed (or isn't on PATH).", "containers": []}
    except subprocess.TimeoutExpired:
        return {"status": "error", "message": "Docker didn't respond in time.", "containers": []}
    if r.returncode != 0 and "permission denied" in (r.stderr or "").lower() and shutil.which("sg"):
        try:      # in the docker group but not logged in again yet
            r2 = run(["sg", "docker", "-c", f"{shlex.quote(exe)} ps --format '{{{{json .}}}}'"], capture_output=True, text=True, timeout=5)
            if r2.returncode == 0:
                r = r2
        except (OSError, subprocess.TimeoutExpired):
            pass
    if r.returncode != 0:
        st, msg = classify_error(r.stderr)
        return {"status": st, "message": msg, "containers": []}
    containers = []
    for line in r.stdout.splitlines():
        try:
            c = json.loads(line)
        except ValueError:
            continue
        containers.append({"id": str(c.get("ID", ""))[:12], "name": c.get("Names", ""),
                           "image": c.get("Image", ""), "status": c.get("Status", ""), "ports": c.get("Ports", "")})
    msg = f"{len(containers)} container{'s' if len(containers) != 1 else ''} running"
    return {"status": "ok", "message": msg, "containers": containers}
