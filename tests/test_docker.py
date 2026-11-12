import subprocess
from types import SimpleNamespace as R

from core.docker_info import docker_ps


def run_returning(code, out="", err=""):
    return lambda *a, **k: R(returncode=code, stdout=out, stderr=err)


def test_missing():
    assert docker_ps(find=lambda: None)["status"] == "missing"


def test_ok_parses_containers():
    out = '{"ID":"abcdef1234567890","Names":"web","Image":"nginx","Status":"Up 2m","Ports":"80/tcp"}\nbad line\n'
    r = docker_ps(run=run_returning(0, out), find=lambda: "docker")
    assert r["status"] == "ok" and r["containers"][0]["id"] == "abcdef123456" and "1 container" in r["message"]


def test_daemon_not_running():
    r = docker_ps(run=run_returning(1, err="Cannot connect to the Docker daemon"), find=lambda: "docker")
    assert r["status"] == "stopped" and "not running" in r["message"]


def test_permission_denied():
    r = docker_ps(run=run_returning(1, err="permission denied while trying to connect"), find=lambda: "docker")
    assert r["status"] == "permission"


def test_timeout_and_vanishing_binary():
    def boom(*a, **k):
        raise subprocess.TimeoutExpired("docker", 5)
    assert docker_ps(run=boom, find=lambda: "docker")["status"] == "error"

    def gone(*a, **k):
        raise FileNotFoundError()
    assert docker_ps(run=gone, find=lambda: "docker")["status"] == "missing"
