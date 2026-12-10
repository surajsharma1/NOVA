import subprocess

import pytest

from core.api import build_dispatcher
from core.auth import Profile, system_authenticate
from core.bridge import ApiError
from core.db import Database
from core.settings import Settings


def make(auth_msg=""):
    calls = []
    p = Profile(Settings(Database(":memory:")), lambda: calls.append(1) or auth_msg)
    return p, calls


def test_fresh_install_needs_setup_and_is_not_locked():
    p, _ = make()
    assert p.state() == {"name": "", "needsSetup": True, "lockEnabled": False, "locked": False}


def test_setup_saves_clean_name_once():
    p, _ = make()
    assert p.setup("  Suraj   Sharma ", True)["name"] == "Suraj Sharma"
    with pytest.raises(ApiError):
        p.setup("x", True)


@pytest.mark.parametrize("bad", ["", "   ", None, 5, "a" * 61, "bad\x00name"])
def test_setup_rejects_bad_names(bad):
    p, _ = make()
    with pytest.raises(ApiError):
        p.setup(bad, True)
    assert p.state()["needsSetup"]


def test_lock_unlock_flow_uses_the_system_prompt():
    db = Database(":memory:")
    p1 = Profile(Settings(db)); p1.setup("A", True)
    calls = []
    p2 = Profile(Settings(db), lambda pw: calls.append(pw) or "")      # a new start: locked again
    assert p2.state()["locked"] is True
    assert p2.gate("notes.list") and p2.gate("profile.get") is None
    assert p2.unlock("secret")["locked"] is False and calls == ["secret"]
    assert p2.gate("notes.list") is None
    p2.lock()
    assert p2.state()["locked"] is True


def test_wrong_password_keeps_it_locked():
    db = Database(":memory:")
    Profile(Settings(db)).setup("A", True)
    p = Profile(Settings(db), lambda pw: "That didn't work")
    with pytest.raises(ApiError, match="didn't work"):
        p.unlock("bad")
    assert p.state()["locked"] is True and p.gate("docker.ps")


def test_lock_off_never_locks():
    p, _ = make()
    p.setup("A", False)
    with pytest.raises(ApiError):
        p.lock()
    assert p.gate("notes.list") is None


def test_dispatcher_blocks_window_calls_but_not_internal_ones():
    db = Database(":memory:")
    Profile(Settings(db)).setup("A", True)
    api = build_dispatcher(db, authenticate=lambda pw: "")
    r = api.call("notes.list", {}, external=True)
    assert r["ok"] is False and r["locked"] is True
    assert api.call("notes.list", {})["ok"] is True                     # the pill and other internal callers are unaffected
    assert api.call("profile.get", {}, external=True)["data"]["locked"] is True
    assert api.call("auth.unlock", {"password": "x"}, external=True)["ok"]
    assert api.call("notes.list", {}, external=True)["ok"]


def test_lock_setting_survives_and_cannot_be_turned_off_while_locked():
    db = Database(":memory:")
    Profile(Settings(db)).setup("A", True)
    api = build_dispatcher(db, authenticate=lambda pw: "")
    assert api.call("profile.update", {"lock": False}, external=True)["ok"] is False


def test_sudo_results_become_friendly_messages():
    def run(code, err=""):
        return lambda argv, **k: subprocess.CompletedProcess(argv, code, "", err)
    assert system_authenticate("pw", run(0)) == ""
    assert "wrong" in system_authenticate("pw", run(1, "sudo: 1 incorrect password attempt"))
    assert "administrator" in system_authenticate("pw", run(1, "suraj is not in the sudoers file."))
    for bad in ("", None, "a\nb", "x" * 2000):
        assert "Enter" in system_authenticate(bad, run(0))


def test_password_goes_only_to_sudo_stdin():
    seen = []
    def run(argv, **k):
        seen.append((argv, k))
        return subprocess.CompletedProcess(argv, 0, "", "")
    system_authenticate("s3cret", run)
    argv, kw = seen[0]
    assert "s3cret" not in " ".join(argv) and kw["input"] == "s3cret\n" and "s3cret" not in str(kw.get("env"))
    assert seen[1][0] == ["sudo", "-k"]                                 # the check leaves no sudo session behind


def test_too_many_wrong_passwords_lock_the_screen_for_a_while():
    db = Database(":memory:")
    Profile(Settings(db)).setup("A", True)
    t = [100.0]
    p = Profile(Settings(db), lambda pw: "" if pw == "right" else "That didn't work - wrong", clock=lambda: t[0])
    for _ in range(5):
        with pytest.raises(ApiError, match="wrong"):
            p.unlock("nope")
    with pytest.raises(ApiError, match="Too many"):
        p.unlock("right")
    t[0] += 31
    assert p.unlock("right")["locked"] is False


def test_add_switch_and_remove_profiles():
    p = Profile(Settings(Database(":memory:")), lambda pw: "")
    p.setup("Suraj", False)
    assert p.profiles() == {"active": "Suraj", "profiles": [{"name": "Suraj", "lock": False}]}
    p.add("Priti", True)
    assert p.state()["name"] == "Priti" and not p.state()["locked"]
    assert [x["name"] for x in p.profiles()["profiles"]] == ["Suraj", "Priti"]
    p.switch("Suraj")
    assert p.state()["name"] == "Suraj" and not p.state()["lockEnabled"]
    p.switch("Priti")
    assert p.state()["locked"]                      # a locked profile asks for the password after switching
    p.unlock("pw")
    p.remove("Suraj")
    assert [x["name"] for x in p.profiles()["profiles"]] == ["Priti"]


def test_profile_errors():
    p = Profile(Settings(Database(":memory:")), lambda pw: "")
    p.setup("Suraj", False)
    for bad in (lambda: p.add("suraj", False), lambda: p.add("  ", False), lambda: p.switch("Nobody"),
                lambda: p.remove("Suraj"), lambda: p.remove("Nobody")):
        try:
            bad()
        except ApiError:
            continue
        raise AssertionError("expected ApiError")


def test_rename_keeps_the_profile_list_in_step():
    p = Profile(Settings(Database(":memory:")), lambda pw: "")
    p.setup("Suraj", False)
    p.add("Priti", False)
    p.update(name="Priti S")
    assert [x["name"] for x in p.profiles()["profiles"]] == ["Suraj", "Priti S"]


def test_login_as_another_profile_needs_the_password():
    seen = []
    p = Profile(Settings(Database(":memory:")), lambda pw: seen.append(pw) or ("" if pw == "ok" else "That didn't work - the admin password was wrong."))
    p.setup("Suraj", True)
    p.add("Priti", False)
    p.switch("Suraj")
    p.lock()
    with pytest.raises(ApiError):
        p.unlock("wrong", "Priti")
    assert p.state()["name"] == "Suraj" and p.state()["locked"]       # a wrong password changes nothing
    assert p.unlock("ok", "Priti")["name"] == "Priti" and not p.state()["locked"]
