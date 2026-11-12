from types import SimpleNamespace as R

import pytest

from core.vault import MAX_FAILS, Vault, VaultError


class Env:
    def __init__(self, tmp_path, code=0):
        (tmp_path / "vault").mkdir()
        (tmp_path / "vault" / "cryfs.config").write_text("x")
        self.mounted, self.calls, self.code, self.t, self.busy = False, [], code, 1000.0, []
        self.v = Vault(tmp_path / "vault", tmp_path / "mnt", run=self.run, which=lambda n: f"/usr/bin/{n}",
                       ismount=lambda p: self.mounted, clock=lambda: self.t, sleep=lambda s: None, files=lambda m: self.busy, spawn=lambda argv, cwd=None: self.calls.append(("spawn", argv)))

    def run(self, cmd, **kw):
        self.calls.append((cmd, kw))
        if "cryfs-unmount" in cmd[0]:
            self.mounted = False
            return R(returncode=0, stderr="", stdout="")
        if self.code == 0:
            self.mounted = True
        return R(returncode=self.code, stderr="", stdout="")


def test_password_goes_only_to_stdin(tmp_path):
    e = Env(tmp_path)
    e.v.unlock("s3cret pass")
    cmd, kw = e.calls[0]
    assert kw["input"] == "s3cret pass\n"
    assert "s3cret pass" not in " ".join(cmd) and "s3cret pass" not in str(kw.get("env", {}).values())
    assert kw["env"]["CRYFS_FRONTEND"] == "noninteractive" and kw["env"]["CRYFS_NO_UPDATE_CHECK"] == "true"
    assert isinstance(cmd, list) and e.v.status()["mounted"]
    import subprocess
    assert kw["stderr"] == subprocess.STDOUT and "capture_output" not in kw and kw["stdout"] is not subprocess.PIPE


def test_already_mounted_is_noop(tmp_path):
    e = Env(tmp_path)
    e.mounted = True
    assert e.v.unlock("x")["mounted"] and e.calls == []


@pytest.mark.parametrize("pw", ["", None, "a\nb", "x" * 2000, "a\0b"])
def test_bad_passwords_rejected_before_running(tmp_path, pw):
    e = Env(tmp_path)
    with pytest.raises(VaultError):
        e.v.unlock(pw)
    assert e.calls == []


def test_wrong_password_then_lockout_then_recovery(tmp_path):
    e = Env(tmp_path, code=11)
    for _ in range(MAX_FAILS):
        with pytest.raises(VaultError, match="Wrong password"):
            e.v.unlock("nope")
    with pytest.raises(VaultError, match="Too many"):
        e.v.unlock("nope")
    n_calls = len(e.calls)
    assert e.v.status()["waitSeconds"] > 0 and len(e.calls) == n_calls   # no cryfs call while locked out
    e.t += 61
    e.code = 0
    assert e.v.unlock("right")["mounted"]


def test_other_failures_do_not_count_or_leak(tmp_path):
    e = Env(tmp_path, code=20)
    with pytest.raises(VaultError, match="code 20"):
        e.v.unlock("pw")
    assert e.v._fails == 0


def test_exit_zero_but_no_mount_is_reported_honestly(tmp_path):
    e = Env(tmp_path)
    e.v._run = lambda cmd, **kw: R(returncode=0)
    with pytest.raises(VaultError, match="did not mount"):
        e.v.unlock("pw")


def test_lock_and_open(tmp_path):
    e = Env(tmp_path)
    with pytest.raises(VaultError, match="locked"):
        e.v.open_folder()
    e.v.unlock("pw")
    e.v.open_folder()
    assert e.calls[-1] == ("spawn", ["xdg-open", e.v.mount])
    assert e.v.lock()["mounted"] is False
    assert e.v.lock()["mounted"] is False    # idempotent


def test_missing_cryfs_or_vault(tmp_path):
    v = Vault(tmp_path / "nope", tmp_path / "m", search_roots=[], which=lambda n: None, ismount=lambda p: False)
    with pytest.raises(VaultError, match="not installed"):
        v.unlock("x")
    v2 = Vault(tmp_path / "nope", tmp_path / "m", search_roots=[], which=lambda n: "/x", ismount=lambda p: False)
    with pytest.raises(VaultError, match="not found"):
        v2.unlock("x")


def test_refuses_empty_folder_so_cryfs_never_creates_a_new_vault(tmp_path):
    (tmp_path / "empty").mkdir()
    calls = []
    v = Vault(tmp_path / "empty", tmp_path / "m", search_roots=[], run=lambda *a, **k: calls.append(a), which=lambda n: "/x", ismount=lambda p: False)
    with pytest.raises(VaultError, match="not found"):
        v.unlock("any")
    assert calls == []


def test_waits_briefly_for_mount_to_appear(tmp_path):
    e = Env(tmp_path)
    seen = {"n": 0}
    real = e.run

    def run(cmd, **kw):
        real(cmd, **kw)
        e.mounted = False                      # mount not visible yet
        return R(returncode=0, stderr="", stdout="")
    e.v._run = run
    e.v._ismount = lambda p: (seen.__setitem__("n", seen["n"] + 1), seen["n"] > 4)[1]
    assert e.v.unlock("pw")["mounted"]


def test_failure_reason_from_cryfs_output_is_shown(tmp_path):
    e = Env(tmp_path)
    def run(cmd, **kw):
        kw["stdout"].write("Mounting filesystem.\nfusermount3: mount failed: Operation not permitted\n")
        return R(returncode=0)
    e.v._run = run
    with pytest.raises(VaultError, match="Operation not permitted"):
        e.v.unlock("pw")


def test_dead_mount_is_cleared_before_unlocking(tmp_path, monkeypatch):
    import errno, os
    e = Env(tmp_path)
    real = os.stat
    def stat(p, *a, **k):
        if str(p) == e.v.mount:
            raise OSError(errno.ENOTCONN, "Transport endpoint is not connected")
        return real(p, *a, **k)
    monkeypatch.setattr(os, "stat", stat)
    monkeypatch.setattr(os, "makedirs", lambda *a, **k: None)
    e.v.unlock("pw")
    assert e.calls[0][0][:2] == ["/usr/bin/fusermount3", "-uz"]


def test_state_machine_and_recovery_of_an_already_mounted_vault(tmp_path):
    e = Env(tmp_path)
    assert e.v.status()["state"] == "locked"
    e.mounted = True                       # mounted before NOVA started / by someone else
    assert e.v.status()["state"] == "unlocked"
    e.mounted = False                      # unmounted behind NOVA's back
    s = e.v.status()
    assert s["state"] == "locked" and "outside NOVA" in s["notice"]
    e.v.unlock("pw")
    assert e.v.status()["notice"] == ""


def test_states_while_working_and_error_after_failure(tmp_path):
    e = Env(tmp_path, code=20)
    seen = []
    real = e.run
    def run(cmd, **kw):
        seen.append(e.v.status()["state"])
        return real(cmd, **kw)
    e.v._run = run
    with pytest.raises(VaultError):
        e.v.unlock("pw")
    assert seen == ["unlocking"]
    s = e.v.status()
    assert s["state"] == "error" and "code 20" in s["error"]


def test_second_action_while_one_runs_is_refused(tmp_path):
    e = Env(tmp_path)
    inner = []
    real = e.run
    def run(cmd, **kw):
        try:
            e.v.unlock("pw")
        except VaultError as x:
            inner.append(str(x))
        return real(cmd, **kw)
    e.v._run = run
    e.v.unlock("pw")
    assert inner and "still running" in inner[0]


def test_lock_refuses_while_files_are_open_and_never_unmounts(tmp_path):
    e = Env(tmp_path)
    e.v.unlock("pw")
    e.busy = [{"pid": 7, "name": "okular"}]
    n = len(e.calls)
    with pytest.raises(VaultError, match="okular"):
        e.v.lock()
    assert len(e.calls) == n and e.v.status()["mounted"] and e.v.status()["state"] == "unlocked"
    assert e.v.busy_files() == e.busy
    e.busy = []
    assert e.v.lock()["state"] == "locked"


def test_lock_is_not_reported_when_unmount_fails(tmp_path):
    e = Env(tmp_path)
    e.v.unlock("pw")
    e.v._run = lambda cmd, **kw: R(returncode=1, stderr="busy", stdout="")
    with pytest.raises(VaultError, match="still mounted"):
        e.v.lock()
    assert e.v.status()["mounted"] and e.v.status()["state"] == "unlocked"


def test_lock_never_uses_lazy_or_force_flags(tmp_path):
    e = Env(tmp_path)
    e.v._which = lambda n: None if n == "cryfs-unmount" else f"/usr/bin/{n}"
    e.v.unlock("pw")
    e.v._run = lambda cmd, **kw: (e.calls.append(cmd), setattr(e, "mounted", False), R(returncode=0))[2]
    e.v.lock()
    assert e.calls[-1] == ["/usr/bin/fusermount3", "-u", e.v.mount]


def test_location_is_remembered_in_settings_and_validated(tmp_path):
    class S(dict):
        def get(self, k, d=""): return dict.get(self, k, d)
        def set(self, k, v): self[k] = v
    st = S()
    v = Vault(settings=st, search_roots=[], which=lambda n: "/x", ismount=lambda p: False)
    v.set_location(str(tmp_path / "enc"), str(tmp_path / "mnt"))
    assert Vault(settings=st).location() == {"vault": str(tmp_path / "enc"), "mount": str(tmp_path / "mnt")}
    for a, b in [(str(tmp_path / "x"), str(tmp_path / "x")), (str(tmp_path / "x"), str(tmp_path / "x" / "m")), ("", "/m")]:
        with pytest.raises(VaultError):
            v.set_location(a, b)
    v._ismount = lambda p: True
    with pytest.raises(VaultError, match="Lock the vault"):
        v.set_location(str(tmp_path / "a"), str(tmp_path / "b"))


def test_open_files_finds_a_process_holding_the_mount(tmp_path):
    from core.vault import open_files
    f = open(tmp_path / "held", "w")
    try:
        assert any(p["pid"] == __import__("os").getpid() for p in open_files(str(tmp_path), skip_pid=-1))
        assert open_files(str(tmp_path)) == []        # NOVA's own pid is skipped by default
    finally:
        f.close()


def test_finds_a_vault_that_is_not_where_settings_say(tmp_path):
    real = tmp_path / "docs" / "deep" / ".Private"
    real.mkdir(parents=True)
    (real / "cryfs.config").write_text("x")
    v = Vault(tmp_path / "wrong", tmp_path / "m", search_roots=[str(tmp_path / "docs")], which=lambda n: "/x", ismount=lambda p: False)
    s = v.status()
    assert s["exists"] and s["vault"] == str(real)


def test_autolocate_never_adopts_empty_dirs(tmp_path):
    (tmp_path / "docs" / "empty").mkdir(parents=True)
    v = Vault(tmp_path / "wrong", tmp_path / "m", search_roots=[str(tmp_path / "docs")], which=lambda n: "/x", ismount=lambda p: False)
    assert v.status()["exists"] is False
