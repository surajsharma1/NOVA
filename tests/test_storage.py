import importlib.machinery
import importlib.util
import json
import os
import threading
import time
from pathlib import Path

import pytest

from core import storage
from core.storage import UserCleaner, purge_children, size_of
from core.storage_jobs import HelperClient, StorageError, StorageService, catalog, helper_problem


def load_helper():
    path = str(Path(__file__).resolve().parent.parent / "helper" / "nova-helper")
    loader = importlib.machinery.SourceFileLoader("nova_helper", path)
    spec = importlib.util.spec_from_loader("nova_helper", loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


@pytest.fixture
def home(tmp_path):
    h = tmp_path / "home"
    (h / ".cache" / "app").mkdir(parents=True)
    (h / ".cache" / "app" / "blob").write_bytes(b"x" * 10000)
    (h / ".cache" / "nova").mkdir()
    (h / ".cache" / "nova" / "keep").write_bytes(b"y")
    (h / ".local/share/Trash/files").mkdir(parents=True)
    (h / ".local/share/Trash/info").mkdir()
    (h / ".local/share/Trash/files" / "old.bin").write_bytes(b"z" * 5000)
    (h / "Documents").mkdir()
    (h / "Documents" / "precious.txt").write_text("keep me")
    return h


def cleaner(home, tmp_path, **kw):
    tmp = tmp_path / "tmp"
    tmp.mkdir(exist_ok=True)
    return UserCleaner(home=home, uid=os.getuid(), tmp=str(tmp), mounts=(), **kw)


# ---- user-level cleaning
def test_trash_and_cache_cleaned_but_documents_and_nova_cache_kept(home, tmp_path):
    c = cleaner(home, tmp_path)
    assert c.sizes()["trash"] > 0 and c.sizes()["user_cache"] > 0
    assert c.clean("trash")["freed"] > 0 and c.clean("user_cache")["freed"] > 0
    assert not list((home / ".local/share/Trash/files").iterdir())
    assert (home / ".cache" / "nova" / "keep").exists() and not (home / ".cache" / "app").exists()
    assert (home / "Documents" / "precious.txt").read_text() == "keep me"
    assert (home / ".cache").is_dir()                       # the directory itself stays


def test_dry_run_deletes_nothing(home, tmp_path):
    c = cleaner(home, tmp_path)
    r = c.clean("user_cache", dry=True)
    assert r["freed"] > 0 and (home / ".cache" / "app" / "blob").exists()
    assert c.clean("trash", dry=True)["freed"] > 0 and (home / ".local/share/Trash/files/old.bin").exists()


def test_symlinks_are_never_followed(home, tmp_path):
    victim = tmp_path / "victim"
    victim.mkdir()
    (victim / "important").write_text("do not delete")
    (home / ".cache" / "evil").symlink_to(victim)               # symlink to a dir elsewhere
    (home / ".cache" / "evilfile").symlink_to(victim / "important")
    cleaner(home, tmp_path).clean("user_cache")
    assert (victim / "important").read_text() == "do not delete"
    assert not (home / ".cache" / "evil").exists()              # the link itself is removed
    assert purge_children(str(home / "Documents" / "nope")) == 0


def test_trash_symlink_dir_is_ignored(tmp_path, home):
    victim = tmp_path / "v"
    (victim / "files").mkdir(parents=True)
    (victim / "files" / "x").write_text("x")
    import shutil
    shutil.rmtree(home / ".local/share/Trash")
    (home / ".local/share/Trash").symlink_to(victim)
    cleaner(home, tmp_path).clean("trash")
    assert (victim / "files" / "x").exists()


def test_tmp_old_only_old_own_regular_files(home, tmp_path):
    c = cleaner(home, tmp_path)
    old, new = Path(c.tmp) / "old", Path(c.tmp) / "new"
    old.write_bytes(b"x" * 4096)
    new.write_bytes(b"x")
    past = time.time() - 8 * 86400
    os.utime(old, (past, past))
    (Path(c.tmp) / "link").symlink_to(old)
    os.utime(Path(c.tmp) / "link", (past, past), follow_symlinks=False)
    assert c.clean("tmp_old")["freed"] > 0
    assert not old.exists() and new.exists()


def test_unknown_user_action():
    with pytest.raises(ValueError):
        UserCleaner().clean("rm_rf_home")


def test_status_levels(tmp_path):
    s = storage.status(str(tmp_path), extra=())
    assert s["drives"][0]["level"] in ("ok", "warn", "high", "critical") and s["drives"][0]["total"] > 0


def test_largest_files_sorted_and_budgeted(home):
    (home / "big.bin").write_bytes(b"x" * 50000)
    (home / "small.bin").write_bytes(b"x" * 10)
    res = storage.largest_files(home, limit=2)
    assert res[0]["path"].endswith("big.bin") and res[0]["size"] == 50000
    assert storage.largest_files(home, budget_s=-1) == []


# ---- root helper (pure functions, run against temp dirs)
def test_helper_purge_never_follows_symlinks_or_deletes_the_dir(tmp_path):
    h = load_helper()
    target, victim = tmp_path / "cache", tmp_path / "victim"
    target.mkdir(); victim.mkdir()
    (victim / "keep").write_text("1")
    (target / "a").write_bytes(b"x" * 9000)
    (target / "sub").mkdir(); (target / "sub" / "b").write_bytes(b"y")
    (target / "lnk").symlink_to(victim)
    assert h.purge_children(str(target), dry=True) > 0 and (target / "a").exists()
    h.purge_children(str(target), dry=False)
    assert target.is_dir() and list(target.iterdir()) == [] and (victim / "keep").exists()
    (tmp_path / "linkdir").symlink_to(victim)
    assert h.purge_children(str(tmp_path / "linkdir"), False) == 0 and (victim / "keep").exists()


def test_helper_old_log_patterns(tmp_path):
    h = load_helper()
    for n in ("syslog", "syslog.1", "syslog.2.gz", "x.old", "auth.log", "kern.log.10", "wtmp"):
        (tmp_path / n).write_text("l")
    (tmp_path / "real.log").write_text("l")
    (tmp_path / "link.gz").symlink_to(tmp_path / "real.log")
    names = sorted(os.path.basename(p) for p in h.old_logs(str(tmp_path)))
    assert names == ["syslog.1", "syslog.2.gz", "x.old"]        # single-digit rotations like the original script; no symlinks


def test_helper_refuses_bad_invocations(monkeypatch, capsys, tmp_path):
    h = load_helper()
    monkeypatch.setattr(h, "LOCK", str(tmp_path / "lock"))
    monkeypatch.setattr(os, "geteuid", lambda: 1000)
    assert h.main(["scan"]) == 1                                  # must be root
    monkeypatch.setattr(os, "geteuid", lambda: 0)
    for argv in ([], ["rm"], ["clean"], ["clean", "format_disk"], ["clean", "--evil", "journal"],
                 ["clean", "../../bin/sh"], ["clean", "journal; id"]):
        assert h.main(argv) == 2, argv
    capsys.readouterr()


def test_helper_clean_runs_only_allowlisted_handlers_and_reports(monkeypatch, capsys, tmp_path):
    h = load_helper()
    monkeypatch.setattr(h, "LOCK", str(tmp_path / "lock"))
    monkeypatch.setattr(os, "geteuid", lambda: 0)
    seen = []
    monkeypatch.setattr(h, "HANDLERS", {**h.HANDLERS, "journal": lambda dry, deep: (seen.append((dry, deep)), ("ok", "j"))[1],
                                        "snap": lambda dry, deep: 1 / 0})
    assert h.main(["clean", "--dry-run", "--deep", "journal", "snap", "journal"]) == 0
    events = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert seen == [(True, True)]                                  # duplicate action ran once
    done = {e["action"]: e for e in events if e["event"] == "done"}
    assert done["journal"]["status"] == "ok" and done["snap"]["status"] == "failed"   # a crash is reported, run continues
    assert events[-1]["event"] == "finished" and events[-1]["dry"] is True


def test_helper_never_uses_a_shell():
    src = (Path(__file__).resolve().parent.parent / "helper" / "nova-helper").read_text()
    assert "shell=True" not in src and "os.system" not in src and "eval(" not in src


# ---- job service with a fake helper
class FakeHelper(HelperClient):
    def __init__(self, problem=None, events=(), code=0, boom=None):
        self._p, self.events, self.code, self.boom, self.calls = problem, events, code, boom, []

    def problem(self): return self._p

    def run(self, args, on_event, stop):
        self.calls.append(args)
        if self.boom:
            raise self.boom
        for e in self.events:
            on_event(e)
        return self.code


def wait(svc, jid):
    for _ in range(300):
        s = svc.status(jid)
        if s["status"] != "running":
            return s
        time.sleep(0.02)
    raise AssertionError("job did not finish")


def test_clean_job_splits_user_and_root_work(home, tmp_path):
    helper = FakeHelper(events=[{"event": "start", "action": "journal"}, {"event": "done", "action": "journal", "status": "ok", "message": "journal trimmed"},
                                {"event": "finished", "freed": 2048, "dry": False}])
    svc = StorageService(cleaner(home, tmp_path), helper)
    s = wait(svc, svc.start("clean", ["user_cache", "journal"]))
    assert s["status"] == "ok" and s["freed"] >= 2048 + 10000
    assert helper.calls == [["clean", "journal"]]                  # only the root action goes to the helper
    assert not (home / ".cache" / "app").exists()


def test_dry_run_flag_forwarded_and_nothing_deleted(home, tmp_path):
    helper = FakeHelper(events=[{"event": "finished", "freed": 0, "dry": True}])
    svc = StorageService(cleaner(home, tmp_path), helper)
    s = wait(svc, svc.start("clean", ["user_cache", "apt_cache"], dry=True, deep=True))
    assert helper.calls == [["clean", "--dry-run", "--deep", "apt_cache"]] and (home / ".cache" / "app" / "blob").exists()
    assert "Would free" in s["log"][-1]["message"]


@pytest.mark.parametrize("acts", [[], ["format_disk"], ["trash", "../x"]])
def test_unknown_actions_rejected(home, tmp_path, acts):
    with pytest.raises(StorageError):
        StorageService(cleaner(home, tmp_path), FakeHelper()).start("clean", acts)
    with pytest.raises(StorageError):
        StorageService(cleaner(home, tmp_path), FakeHelper()).start("nuke")


def test_missing_helper_and_cancelled_auth_are_friendly(home, tmp_path):
    svc = StorageService(cleaner(home, tmp_path), FakeHelper(boom=StorageError("Authentication was cancelled or denied")))
    s = wait(svc, svc.start("clean", ["journal"]))
    assert s["status"] == "failed" and "cancelled" in s["log"][-1]["message"]
    svc2 = StorageService(cleaner(home, tmp_path), FakeHelper(problem="Admin helper is not installed"))
    s2 = wait(svc2, svc2.start("scan"))
    assert s2["status"] == "ok" and s2["result"]["sizes"]["trash"] >= 0 and any("not installed" in l["message"] for l in s2["log"])


def test_only_one_job_at_a_time(home, tmp_path):
    gate = threading.Event()

    class Slow(FakeHelper):
        def run(self, args, on_event, stop):
            gate.wait(3)
            return 0
    svc = StorageService(cleaner(home, tmp_path), Slow())
    jid = svc.start("clean", ["journal"])
    with pytest.raises(StorageError, match="still running"):
        svc.start("clean", ["journal"])
    gate.set()
    wait(svc, jid)


def test_helper_permission_checks(tmp_path):
    f, pol = tmp_path / "helper", tmp_path / "x.policy"
    assert "not installed" in helper_problem(str(tmp_path / "missing"), str(pol))
    f.write_text("x"); pol.write_text("p")
    assert "unsafe permissions" in helper_problem(str(f), str(pol))           # owned by us, not root
    assert helper_problem("/usr/bin/true", str(pol)) is None                 # root-owned, not group/world-writable
    assert "Polkit" in helper_problem("/usr/bin/true", str(tmp_path / "nope"))


def test_catalog_marks_risky_and_root():
    c = {r["id"]: r for r in catalog()}
    assert c["apt_autoremove"]["risky"] and c["apt_autoremove"]["root"] and not c["trash"]["root"]


def test_helper_client_translates_cancel(tmp_path):
    class P:
        stdout, returncode = iter(()), 126
        def wait(self): pass
        def terminate(self): pass
    client = HelperClient(popen=lambda *a, **k: P(), problem=lambda: None)
    with pytest.raises(StorageError, match="cancelled"):
        client.run(["scan"], lambda e: None, threading.Event())
