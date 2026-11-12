import os
import stat
from types import SimpleNamespace as R

import pytest

from core.deps import Deps, DepsError


class S(dict):
    def get(self, k, d=""): return dict.get(self, k, d)
    def set(self, k, v): self[k] = v


def exe(path, body="#!/bin/sh\n"):
    path.write_text(body)
    path.chmod(path.stat().st_mode | stat.S_IXUSR)
    return str(path)


def test_found_on_path_or_missing():
    d = Deps(S(), which=lambda n: "/usr/bin/cryfs" if n == "cryfs" else None)
    assert d.find("cryfs") == "/usr/bin/cryfs" and d.find("nothing") is None
    assert d.item("cryfs")["found"] == "/usr/bin/cryfs"


def test_locate_file_or_folder_and_it_wins_over_path(tmp_path):
    s = S()
    d = Deps(s, which=lambda n: "/usr/bin/docker")
    p = exe(tmp_path / "docker")
    assert d.locate("docker", p)["found"] == p
    assert d.locate("docker", str(tmp_path))["custom"] is True      # a folder containing it also works
    assert d.find("docker") == p and d.resolve("docker") == p and d.resolve("ffmpeg") == "ffmpeg"
    assert d.forget("docker")["custom"] is False


def test_locate_rejects_wrong_things(tmp_path):
    d = Deps(S(), which=lambda n: None)
    other = exe(tmp_path / "python3")
    for bad in ["", "relative/docker", str(tmp_path / "missing"), other, str(tmp_path / "x\0")]:
        with pytest.raises(DepsError):
            d.locate("docker", bad)
    with pytest.raises(DepsError):
        d.locate("rm", other)                      # only catalogued programs


def test_cryfs_helpers_are_found_beside_a_chosen_cryfs(tmp_path):
    s = S()
    d = Deps(s, which=lambda n: None)
    exe(tmp_path / "cryfs"); u = exe(tmp_path / "cryfs-unmount")
    d.locate("cryfs", str(tmp_path / "cryfs"))
    assert d.which("cryfs-unmount") == u


def test_install_command_is_built_only_from_the_catalog():
    d = Deps(S(), which=lambda n: f"/usr/bin/{n}" if n in ("zypper", "pkexec") else None)
    assert d.command("docker") == ["pkexec", "zypper", "--non-interactive", "install", "docker"]
    it = d.item("docker")
    assert it["canInstall"] and it["command"].startswith("sudo zypper")
    d2 = Deps(S(), which=lambda n: "/usr/bin/apt-get" if n == "apt-get" else None)
    assert d2.command("docker")[-1] == "docker.io" and not d2.item("docker")["canInstall"]   # no pkexec
    with pytest.raises(DepsError):
        d2.install("docker")
    with pytest.raises(DepsError):
        d.install("bash")


def test_install_runs_and_reports(tmp_path):
    seen = []
    state = {"found": None}
    def run(cmd, **kw):
        seen.append(cmd)
        state["found"] = "/usr/bin/cryfs"
        return R(returncode=0, stderr="", stdout="")
    d = Deps(S(), which=lambda n: state["found"] if n == "cryfs" else f"/usr/bin/{n}", run=run)
    d._do_install_sync = None
    d._lock.acquire()
    d._do_install("cryfs", d.command("cryfs"))
    assert seen[0][0] == "pkexec" and d.install_status()["state"] == "done"
    d._lock.acquire()
    d._run = lambda cmd, **kw: R(returncode=1, stderr="boom\nE: failed", stdout="")
    d._do_install("cryfs", d.command("cryfs"))
    assert d.install_status()["state"] == "failed" and "E: failed" in d.install_status()["message"]
