import json
import os
import stat
from types import SimpleNamespace as R

import pytest

from core import kwin
from core.kwin import PLUGIN, RELEASE_SCRIPT, SCRIPT, Stealth
from core.secrets import SecretStore


def fake_run(calls, load_out="i 7\n", fail=()):
    def run(cmd, **kw):
        calls.append(cmd)
        name = cmd[6] if len(cmd) > 6 else ""
        ok = name not in fail
        return R(returncode=0 if ok else 1, stdout=load_out if name == "loadScript" and ok else "")
    return run


def test_stealth_loads_constant_script_and_runs_it(tmp_path):
    calls = []
    s = Stealth(run=fake_run(calls), path=tmp_path / "s.js")
    r = s.enable()
    assert r["ok"] and s.loaded
    verbs = [c[6] for c in calls]
    assert verbs == ["unloadScript", "loadScript", "run"]
    assert calls[1][-3:] == ["ss", str(tmp_path / "s.js"), PLUGIN] and calls[2][4] == "/Scripting/Script7"
    assert all(c[:2] == ["busctl", "--user"] for c in calls)
    assert (tmp_path / "s.js").read_text() == SCRIPT
    assert stat.S_IMODE(os.stat(tmp_path / "s.js").st_mode) == 0o600


def test_script_contents_do_what_the_user_asked_and_are_constant():
    assert "excludeFromCapture = true" in SCRIPT and "keepAbove = true" in SCRIPT and "NOVA Pill" in SCRIPT
    assert 'c === "nova"' in SCRIPT and "%(" not in SCRIPT                     # only NOVA's own windows; template fully resolved
    assert "eval(" not in SCRIPT and "callDBus" not in SCRIPT and "Process" not in SCRIPT  # no way to run commands


def test_script_only_uses_apis_that_exist_in_kwin_scripts():
    assert "Qt." not in SCRIPT                      # `Qt` is undefined in KWin scripts (this broke pill docking)
    assert "frameGeometry = {" in SCRIPT and "interactiveMoveResizeFinished" in SCRIPT and "KWin.MaximizeArea" in SCRIPT
    assert "w.move" in SCRIPT and "Math.abs" in SCRIPT      # re-docks after KWin repositions it, but never fights a drag


def test_stealth_failure_modes_are_friendly(tmp_path):
    s = Stealth(run=fake_run([], fail=("loadScript",)), path=tmp_path / "s.js")
    r = s.enable()
    assert not r["ok"] and "Exclude from Capture" in r["message"] and not s.loaded
    assert not Stealth(run=fake_run([], load_out="i -1\n"), path=tmp_path / "t.js").enable()["ok"]
    assert not Stealth(run=fake_run([], fail=("run",)), path=tmp_path / "u.js").enable()["ok"]

    def boom(*a, **k):
        raise FileNotFoundError()
    assert not Stealth(run=boom, path=tmp_path / "v.js").enable()["ok"]


def test_stealth_disable_releases_open_windows_then_unloads(tmp_path):
    calls = []
    s = Stealth(run=fake_run(calls), path=tmp_path / "s.js")
    s.enable()
    calls.clear()
    r = s.disable()
    assert r["ok"] and not s.loaded and not (tmp_path / "s.js").exists()
    assert [c[6] for c in calls] == ["unloadScript", "loadScript", "run", "unloadScript"]   # the release script ran before unloading


def test_release_script_undoes_what_the_stealth_script_does_and_is_constant(tmp_path):
    s = Stealth(run=fake_run([]), path=tmp_path / "s.js")
    s.enable()
    seen = []
    s._start = lambda source: seen.append(source) or ""
    s.disable()
    assert seen == [RELEASE_SCRIPT]
    assert "excludeFromCapture = false" in RELEASE_SCRIPT and "keepAbove = false" in RELEASE_SCRIPT and "%(" not in RELEASE_SCRIPT
    assert "eval(" not in RELEASE_SCRIPT and "callDBus" not in RELEASE_SCRIPT and "Process" not in RELEASE_SCRIPT


def test_disable_when_never_enabled_does_not_touch_kwin():
    calls = []
    r = Stealth(run=fake_run(calls)).disable()
    assert r["ok"] and calls == []


def test_disable_reports_failure_and_stays_enabled(tmp_path):
    s = Stealth(run=fake_run([]), path=tmp_path / "s.js")
    s.enable()
    s._run = fake_run([], fail=("run",))
    r = s.disable()
    assert not r["ok"] and "may stay hidden" in r["message"] and s.loaded


def test_pill_title_matches_script():
    import pill
    assert pill.PILL_TITLE == kwin.PILL_TITLE


# ---- secrets
class FakeKeyring:
    def __init__(self): self.d = {}
    def get_password(self, s, n): return self.d.get((s, n))
    def set_password(self, s, n, v): self.d[(s, n)] = v
    def delete_password(self, s, n): self.d.pop((s, n), None)


def test_secret_store_roundtrip_via_keyring(tmp_path):
    kr = FakeKeyring()
    s = SecretStore(backend=kr, fallback_path=tmp_path / "f.json")
    s.set("key:groq", "gsk_abc")
    assert s.get("key:groq") == "gsk_abc" and s.has("key:groq") and not (tmp_path / "f.json").exists()
    s.delete("key:groq")
    assert not s.has("key:groq")


def test_secret_store_falls_back_to_private_file_when_keyring_breaks(tmp_path):
    class Broken(FakeKeyring):
        def set_password(self, *a): raise RuntimeError("no secret service")
        def get_password(self, *a): raise RuntimeError("no secret service")
    s = SecretStore(backend=Broken(), fallback_path=tmp_path / "d" / "f.json")
    s.set("key:x", "v1")
    assert s.backend_name == "file" and s.get("key:x") == "v1"
    assert stat.S_IMODE(os.stat(tmp_path / "d" / "f.json").st_mode) == 0o600
    assert stat.S_IMODE(os.stat(tmp_path / "d").st_mode) == 0o700
    s.delete("key:x")
    assert json.loads((tmp_path / "d" / "f.json").read_text()) == {}
