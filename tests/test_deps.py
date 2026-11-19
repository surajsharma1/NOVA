import os
import stat
from pathlib import Path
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


# ---- screen capture: an entry that is "ready" when the capture helper can start, and can only be installed
def test_screen_capture_is_ready_only_when_the_helper_check_passes():
    calls = []

    def run(cmd, **kw):
        calls.append(cmd)
        return R(returncode=0 if len(calls) > 1 else 1, stdout="", stderr="")
    now = [100.0]
    d = Deps(S(), which=lambda n: f"/usr/bin/{n}", run=run, clock=lambda: now[0])
    assert d.find("screen-capture") is None and calls[0][-1] == "--check" and calls[0][1].endswith("nova_capture.py")
    assert d.find("screen-capture") is None and len(calls) == 1                 # the answer is kept for a few seconds
    now[0] += 11
    assert d.find("screen-capture") == "ready" and len(calls) == 2
    it = d.item("screen-capture")
    assert it["installOnly"] and it["found"] == "ready" and not d.item("docker")["installOnly"]


def test_screen_capture_install_uses_fixed_packages_and_rechecks(tmp_path):
    state, seen = {"ready": False}, []

    def run(cmd, **kw):
        seen.append(cmd)
        if cmd[0] == "pkexec":
            state["ready"] = True
            return R(returncode=0, stdout="", stderr="")
        return R(returncode=0 if state["ready"] else 1, stdout="", stderr="")
    d = Deps(S(), which=lambda n: f"/usr/bin/{n}" if n in ("zypper", "pkexec") else None, run=run, clock=lambda: 0.0)
    assert d.find("screen-capture") is None
    assert d.command("screen-capture") == ["pkexec", "zypper", "--non-interactive", "install", "typelib-1_0-Gst-1_0",
                                           "gstreamer-plugin-pipewire", "gstreamer-plugins-good", "gstreamer-plugins-base"]
    d._lock.acquire()
    d._do_install("screen-capture", d.command("screen-capture"))
    assert d.install_status()["state"] == "done" and d.find("screen-capture") == "ready"      # not served from the old cached "no"


def test_screen_capture_cannot_be_located_by_hand():
    with pytest.raises(DepsError, match="nothing to locate"):
        Deps(S()).locate("screen-capture", "/usr/bin/python3")


def test_capture_helper_has_a_check_mode_and_lists_what_it_needs():
    src = (Path(__file__).resolve().parent.parent / "capture" / "nova_capture.py").read_text()
    assert '"--check" in argv' in src and all(e in src for e in ("pipewiresrc", "vp8enc", "webmmux"))
