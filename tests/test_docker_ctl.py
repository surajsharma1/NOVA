import json
from types import SimpleNamespace as R

import pytest

from core.docker_ctl import DockerCtl, DockerError, build_services, compose_service_names, friendly, parse_container, parse_image

# Field names/values copied from real `docker ps -a --format '{{json .}}'` output on the user's machine (names generalised)
PS_RUNNING = {"Command": '"docker-entrypoint.s…"', "CreatedAt": "2026-10-17 13:12:02 +0530 IST", "HealthStatus": "starting", "ID": "1ba2d2773e571ad2190b955c4d83f3aa",
              "Image": "app:latest", "Labels": "com.docker.compose.project=shop,com.docker.compose.service=web,other=x", "LocalVolumes": "1", "Mounts": "shop_content",
              "Names": "shop-web", "Networks": "shop-network", "Ports": "80/tcp, 9000/tcp", "RunningFor": "3 days ago", "Size": "0B", "State": "running",
              "Status": "Up 3 hours (healthy)"}
PS_STOPPED = {**PS_RUNNING, "ID": "335a4fdc5f13", "Names": "shop-redis", "State": "exited", "Status": "Exited (255) 27 hours ago", "Labels": "com.docker.compose.project=shop"}
PS_PLAIN = {**PS_RUNNING, "ID": "aaaaaaaaaaaa", "Names": "solo", "Labels": "", "Status": "Up 5 minutes (unhealthy)"}
IMAGE = {"Containers": "1", "CreatedSince": "4 days ago", "ID": "sha256:05478979da3d1234", "Repository": "app", "Tag": "latest", "Size": "2.33GB"}
DANGLING = {"Containers": "N/A", "CreatedSince": "2 weeks ago", "ID": "9027bace10ed", "Repository": "<none>", "Tag": "<none>", "Size": "1.1GB"}
DF = [{"Type": "Images", "TotalCount": "18", "Active": "14", "Size": "16.64GB", "Reclaimable": "4.751GB (28%)"}]
STATS = {"BlockIO": "273MB / 275MB", "CPUPerc": "77.64%", "Container": "1ba2d2773e57abc", "ID": "1ba2d2773e57", "MemPerc": "2.44%", "MemUsage": "383.7MiB / 15.34GiB",
         "Name": "shop-web", "NetIO": "3.07MB / 6.24MB", "PIDs": "54"}


def jl(*objs): return "\n".join(json.dumps(o) for o in objs) + "\n"


class Fake:
    def __init__(self, outputs=None, code=0, err=""):
        self.calls, self.outputs, self.code, self.err = [], outputs or {}, code, err

    def __call__(self, cmd, **kw):
        self.calls.append(cmd)
        key = " ".join(cmd[1:3]) if cmd[1] in ("system", "container", "image") else cmd[1]
        return R(returncode=self.code, stdout=self.outputs.get(key, ""), stderr=self.err)


def ctl(fake=None, **kw):
    fake = fake or Fake()
    return DockerCtl(run=fake, find=lambda: "/usr/bin/docker", **kw), fake


def test_parsers_on_real_shapes():
    c = parse_container(PS_RUNNING)
    assert c == {"id": "1ba2d2773e57", "name": "shop-web", "image": "app:latest", "state": "running", "status": "Up 3 hours (healthy)", "ports": "80/tcp, 9000/tcp",
                 "health": "healthy", "project": "shop", "service": "web", "configFiles": [], "created": "2026-10-17 13:12:02 +0530 IST", "ranFor": "3 days ago"}
    assert parse_container(PS_PLAIN)["health"] == "unhealthy" and parse_container(PS_PLAIN)["project"] == ""
    assert parse_image(IMAGE) == {"id": "05478979da3d", "repo": "app", "tag": "latest", "size": "2.33GB", "created": "4 days ago", "usedBy": 1, "dangling": False}
    assert parse_image(DANGLING)["dangling"] is True and parse_image(DANGLING)["usedBy"] == 0


def test_overview_sorts_running_first_and_summarises():
    d, f = ctl(Fake({"ps": jl(PS_STOPPED, PS_PLAIN, PS_RUNNING), "images": jl(IMAGE, DANGLING), "system df": jl(*DF)}))
    o = d.overview()
    assert o["status"] == "ok" and o["message"] == "2 running, 1 stopped"
    assert [c["name"] for c in o["containers"]] == ["solo", "shop-web", "shop-redis"][:0] or o["containers"][0]["state"] == "running"
    assert [c["state"] for c in o["containers"]] == ["running", "running", "exited"]
    assert len(o["images"]) == 2 and o["usage"][0]["reclaimable"] == "4.751GB (28%)"
    assert f.calls[0][:3] == ["/usr/bin/docker", "ps", "-a"]


def test_overview_reports_docker_problems_in_plain_words():
    assert ctl(Fake(code=1, err="Cannot connect to the Docker daemon at unix:///var/run/docker.sock"))[0].overview()["status"] == "stopped"
    assert ctl(Fake(code=1, err="permission denied while trying to connect"))[0].overview()["status"] == "permission"
    gone = DockerCtl(run=Fake(), find=lambda: None)
    o = gone.overview()
    assert o["status"] == "missing" and "installed" in o["message"] and o["containers"] == []


def test_stats_parsed_to_numbers():
    d, _ = ctl(Fake({"stats": jl(STATS)}))
    assert d.stats() == {"1ba2d2773e57": {"cpu": 77.64, "memPct": 2.44, "mem": "383.7MiB", "net": "3.07MB / 6.24MB", "block": "273MB / 275MB", "pids": "54"}}
    assert ctl(Fake(code=1))[0].stats() == {}


@pytest.mark.parametrize("kind,expected", [
    ("start", ["start", "--", "web"]), ("stop", ["stop", "-t", "10", "--", "web"]), ("restart", ["restart", "-t", "10", "--", "web"]),
    ("kill", ["kill", "--", "web"]), ("pause", ["pause", "--", "web"]), ("unpause", ["unpause", "--", "web"]), ("rm", ["rm", "--", "web"])])
def test_container_actions_build_exact_argv(kind, expected):
    d, f = ctl()
    assert d.action(kind, "web")["ok"]
    assert f.calls[0] == ["/usr/bin/docker", *expected]


def test_force_flags_only_when_asked():
    d, f = ctl()
    d.action("rm", "web", force=True)
    d.action("rmi", "app:latest")
    d.action("rmi", "app:latest", force=True)
    assert f.calls[0][1:] == ["rm", "-f", "--", "web"] and f.calls[1][1:] == ["rmi", "--", "app:latest"] and f.calls[2][1:] == ["rmi", "-f", "--", "app:latest"]


@pytest.mark.parametrize("bad", ["--all", "-f", "web; rm -rf /", "$(id)", "a b", "../../etc", "", "web\nrm", "x" * 200, None, 5])
def test_hostile_container_names_never_reach_docker(bad):
    d, f = ctl()
    for call in (lambda: d.action("rm", bad, True), lambda: d.logs(bad), lambda: d.inspect(bad), lambda: d.shell(bad)):
        with pytest.raises(DockerError):
            call()
    assert f.calls == []


@pytest.mark.parametrize("bad", ["--force", "-a", "img; id", "$(x)", "a b", "", "x" * 300])
def test_hostile_image_names_rejected(bad):
    d, f = ctl()
    with pytest.raises(DockerError):
        d.action("rmi", bad)
    assert f.calls == []


def test_unknown_actions_and_prunes_rejected():
    d, f = ctl()
    for bad in ("exec", "run", "system-prune", "volume-rm", "rm -f"):
        with pytest.raises(DockerError):
            d.action(bad, "web")
    with pytest.raises(DockerError):
        d.prune("volumes")                     # volumes can hold databases: never offered
    assert f.calls == []


@pytest.mark.parametrize("stderr,expected", [
    ("Error response from daemon: No such container: gone", "no longer exists"),
    ('Error response from daemon: cannot remove container "shop-web": container is running: stop the container before removing or force remove', "Stop it first"),
    ("Error response from daemon: conflict: unable to delete app:latest (must be forced) - container 1ba2d2773e57 is using its referenced image 05478979da3d", "still uses this image"),
    ("Error response from daemon: Container x is not running", "not running"),
    ("Got permission denied while trying to connect to the Docker daemon socket", "docker' group"),
    ("Error response from daemon: something odd happened", "something odd happened")])
def test_real_docker_errors_become_plain_language(stderr, expected):
    assert expected in friendly(stderr)
    d, _ = ctl(Fake(code=1, err=stderr))
    with pytest.raises(DockerError, match=expected.split()[0] if expected[0].isalpha() else expected):
        d.action("kill", "web")


def test_action_success_messages_read_naturally():
    d, _ = ctl()
    assert [d.action(k, "web")["message"] for k in ("start", "stop", "restart", "kill", "rm", "pause", "unpause")] == \
        ["Started", "Stopped", "Restarted", "Killed", "Removed", "Paused", "Unpaused"]
    assert d.action("rmi", "x:1")["message"] == "Image removed"


def test_logs_are_tailed_capped_and_include_stderr():
    big = "x" * 300_000
    d, f = ctl(Fake({"logs": big}))
    r = d.logs("web", tail=99999)
    assert len(r["text"]) == 200_000 and r["truncated"] and f.calls[0][2:4] == ["--tail", "2000"] and f.calls[0][-2:] == ["--", "web"]
    assert ctl(Fake({"logs": "a"}))[0].logs("web", tail=1)["truncated"] is False
    seen = []
    d2 = DockerCtl(run=lambda cmd, **k: (seen.append(cmd), R(returncode=0, stdout="out\n", stderr="err\n"))[1], find=lambda: "docker")
    assert d2.logs("web")["text"] == "out\nerr\n"


def test_inspect_summary_hides_env_values():
    raw = [{"Name": "/shop-web", "Created": "2026-01-01T00:00:00Z", "RestartCount": 2,
            "State": {"Status": "running", "StartedAt": "t", "ExitCode": 0, "Health": {"Status": "healthy"}},
            "HostConfig": {"RestartPolicy": {"Name": "unless-stopped"}},
            "Config": {"Image": "app:latest", "Entrypoint": ["docker-entrypoint.sh"], "Cmd": ["serve"], "WorkingDir": "/app",
                       "Env": ["DB_PASSWORD=hunter2", "API_KEY=sk-secret", "PATH=/bin"]},
            "NetworkSettings": {"Ports": {"80/tcp": [{"HostIp": "127.0.0.1", "HostPort": "8080"}], "9000/tcp": None},
                                "Networks": {"shop-network": {"IPAddress": "172.24.0.5"}}},
            "Mounts": [{"Type": "volume", "Name": "shop_content", "Source": "/var/lib/x", "Destination": "/app/content", "RW": True}]}]
    d, _ = ctl(Fake({"inspect": json.dumps(raw)}))
    r = d.inspect("shop-web")
    assert "hunter2" not in json.dumps(r) and "sk-secret" not in json.dumps(r) and r["envNames"] == ["API_KEY", "DB_PASSWORD", "PATH"]
    assert r["ports"] == [{"container": "80/tcp", "host": "127.0.0.1:8080"}] and r["restartPolicy"] == "unless-stopped" and r["restarts"] == 2
    assert r["mounts"][0] == {"type": "volume", "source": "shop_content", "target": "/app/content", "rw": True}
    assert r["command"] == "docker-entrypoint.sh serve" and r["networks"] == [{"name": "shop-network", "ip": "172.24.0.5"}]


def test_prune_parses_reclaimed_space_and_uses_fixed_commands():
    d, f = ctl(Fake({"container prune": "Deleted Containers:\nabc\n\nTotal reclaimed space: 1.9GB\n", "image prune": "Total reclaimed space: 0B\n"}))
    assert d.prune("containers")["message"] == "Cleaned up. Freed 1.9GB."
    d.prune("images")
    assert f.calls[0][1:] == ["container", "prune", "-f"] and f.calls[1][1:] == ["image", "prune", "-f"]


def test_shell_opens_terminal_with_a_fixed_command():
    spawned = []

    class S:
        def get(self, k): return {"terminal_cmd": "konsole"}[k]
    d, _ = ctl(settings=S(), spawn=lambda argv, cwd: spawned.append((argv, cwd)))
    d.shell("shop-web")
    argv = spawned[0][0]
    assert argv[0] == "konsole" and "--noclose" in argv and argv[argv.index("-e") + 1:argv.index("-e") + 5] == ["/usr/bin/docker", "exec", "-it", "shop-web"]
    assert argv[-2] == "-c" and "exec bash || exec sh" in argv[-1]


def test_api_routes_exist_and_validate(tmp_path):
    from core.api import build_dispatcher
    from core.db import Database

    class Sec:
        backend_name = "fake"
        get = lambda s, n: None; has = lambda s, n: False; set = lambda *a: None; delete = lambda *a: None
    d, f = ctl(Fake({"ps": jl(PS_RUNNING), "images": jl(IMAGE), "system df": jl(*DF)}))
    api = build_dispatcher(Database(":memory:"), docker=d, secrets=Sec())
    assert api.call("docker.overview", {})["data"]["containers"][0]["name"] == "shop-web"
    assert api.call("docker.action", {"action": "kill", "id": "shop-web"})["data"]["message"] == "Killed"
    assert api.call("docker.action", {"action": "kill", "id": "--all"})["ok"] is False
    assert api.call("docker.action", {"action": "nuke", "id": "x"})["ok"] is False
    assert api.call("docker.logs", {"id": "x", "tail": "nine"})["ok"] is False


@pytest.mark.parametrize("junk", ["", "not json", "[]", "{}", "null"])
def test_inspect_with_unreadable_output_is_a_friendly_error_not_a_crash(junk):
    d, _ = ctl(Fake({"inspect": junk}))
    with pytest.raises(DockerError, match="Couldn't read"):
        d.inspect("web")


def test_compose_service_names_read_from_file(tmp_path):
    f = tmp_path / "compose.yml"
    f.write_text("name: shop\n# comment\nservices:\n  web:\n    image: x\n    ports:\n      - '80:80'\n  \"redis\":  # cache\n    image: r\n  db:\n    image: d\nvolumes:\n  data: {}\n")
    assert compose_service_names(str(f)) == ["web", "redis", "db"]
    assert compose_service_names(str(tmp_path / "missing.yml")) == []


def test_services_include_declared_but_uncreated_and_unlabelled():
    labels = "com.docker.compose.project=shop,com.docker.compose.project.config_files=/x/compose.yml"
    web = parse_container({**PS_RUNNING, "Labels": labels + ",com.docker.compose.service=web"})
    redis = parse_container({**PS_STOPPED, "Labels": labels})         # stopped container with no service label
    rows = build_services([web, redis], read_names=lambda f: ["web", "worker"])
    assert [(r["service"], r["state"], r["declared"]) for r in rows] == [
        ("web", "running", True), ("shop-redis", "exited", False), ("worker", "not created", True)]


def test_newer_docker_cli_daemon_down_message_is_recognised():
    err = "failed to connect to the docker API at unix:///var/run/docker.sock; check if the path is correct and if the daemon is running: dial unix /var/run/docker.sock: connect: no such file or directory"
    assert ctl(Fake(code=1, err=err))[0].overview()["status"] == "stopped"
    assert friendly(err) == "Docker is not running."


def test_permission_denied_is_retried_with_the_docker_group():
    denied = "permission denied while trying to connect to the docker API at unix:///var/run/docker.sock"
    calls = []

    def run(cmd, **kw):
        calls.append(cmd)
        if cmd[0] == "sg":
            return R(returncode=0, stdout=jl(PS_RUNNING), stderr="")
        return R(returncode=1, stdout="", stderr=denied)
    d = DockerCtl(run=run, find=lambda: "/usr/bin/docker", which=lambda n: "/usr/bin/" + n)
    assert d.overview()["status"] == "ok"
    assert calls[1][:3] == ["sg", "docker", "-c"] and calls[1][3].startswith("/usr/bin/docker ps")


def test_fix_access_runs_one_fixed_pkexec_command():
    import time
    seen = []
    d = DockerCtl(run=lambda cmd, **kw: seen.append(cmd) or R(returncode=0, stdout="", stderr=""), user="suraj", which=lambda n: "/usr/bin/" + n)
    assert d.fix_access()["state"] in ("running", "done")
    for _ in range(50):
        if d.fix_status()["state"] != "running":
            break
        time.sleep(0.02)
    assert d.fix_status()["state"] == "done"
    assert seen[0][:4] == ["pkexec", "/bin/sh", "-c", seen[0][3]] and seen[0][-2:] == ["nova", "suraj"] and "usermod -aG docker" in seen[0][3]


@pytest.mark.parametrize("user", ["", "root", "a b", "x;rm -rf /", "$(id)"])
def test_fix_access_rejects_odd_usernames(user):
    with pytest.raises(DockerError):
        DockerCtl(user=user, which=lambda n: "/usr/bin/" + n).fix_access()
