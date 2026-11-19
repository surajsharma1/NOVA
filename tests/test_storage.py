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
    s = storage.status([str(tmp_path)])
    assert s["drives"][0]["level"] in ("ok", "warn", "high", "critical") and s["drives"][0]["total"] > 0


def test_mounted_drives_lists_real_drives_once_per_filesystem(tmp_path):
    mounts = tmp_path / "mounts"
    mounts.write_text("\n".join([
        "/dev/nvme0n1p3 / btrfs rw 0 0", "/dev/nvme0n1p3 /home btrfs rw 0 0", "/dev/nvme0n1p3 /var btrfs rw 0 0",
        "/dev/nvme0n1p1 /boot/efi vfat rw 0 0", "/dev/sda1 /mnt/Shared ext4 rw 0 0", "/dev/sdb1 /run/media/me/My\\040Disk exfat rw 0 0",
        "tmpfs /tmp tmpfs rw 0 0", "/dev/loop3 /snap/core squashfs ro 0 0", "cryfs /home/me/Private fuse.cryfs rw 0 0", "short"]))
    assert storage.mounted_drives(str(mounts)) == ["/", "/boot/efi", "/mnt/Shared", "/run/media/me/My Disk"]
    assert storage.mounted_drives(str(tmp_path / "missing")) == ["/"]


def test_trash_on_an_unreadable_drive_is_skipped_not_fatal(home, tmp_path, monkeypatch):
    drive = tmp_path / "efi"
    (drive / ".Trash-1000").mkdir(parents=True)
    real_is_dir = Path.is_dir

    def is_dir(self, *a, **k):
        if ".Trash-" in str(self):
            raise PermissionError(13, "Permission denied")
        return real_is_dir(self, *a, **k)
    monkeypatch.setattr(Path, "is_dir", is_dir)
    c = UserCleaner(home=home, uid=1000, tmp=str(tmp_path), mounts=[str(drive)])
    assert c.trash_dirs() == [home / ".local/share/Trash"] and c.sizes()["trash"] > 0


def test_dev_caches_are_cleaned_separately_from_user_cache(home, tmp_path):
    (home / ".npm/_cacache").mkdir(parents=True)
    (home / ".npm/_cacache/x").write_bytes(b"n" * 8000)
    (home / ".local/share/pnpm/store/v3").mkdir(parents=True)
    (home / ".local/share/pnpm/store/v3/y").write_bytes(b"p" * 8000)
    c = cleaner(home, tmp_path)
    assert c.sizes()["dev_cache"] >= 16000 and (home / ".npm/_cacache/x").exists()
    c.clean("user_cache")
    assert (home / ".npm/_cacache/x").exists()                   # a different category: not touched
    assert c.clean("dev_cache", dry=True)["freed"] >= 16000 and (home / ".npm/_cacache/x").exists()
    assert c.clean("dev_cache")["freed"] >= 16000 and not (home / ".npm/_cacache/x").exists() and not (home / ".local/share/pnpm/store/v3").exists()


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
    c = {r["id"]: r for r in catalog(lambda program: True)}
    assert c["apt_autoremove"]["risky"] and c["apt_autoremove"]["root"] and not c["trash"]["root"]
    assert c["snapper"]["riskNote"] and c["zypper_kernels"]["risky"] and not c["zypper_cache"]["risky"]


def test_catalog_only_offers_cleanups_whose_program_is_installed():
    ids = {r["id"] for r in catalog(lambda program: program in {"zypper", "snapper", "journalctl"})}
    assert {"zypper_cache", "zypper_kernels", "snapper", "journal", "crash_logs", "trash", "user_cache", "dev_cache"} <= ids
    assert not ids & {"apt_cache", "apt_autoremove", "snap", "docker_build", "docker_images", "flatpak"}


def test_scan_keeps_notes_and_health_from_the_helper(home, tmp_path):
    health = {"btrfs": {"unallocated": 1}, "deviceErrors": 0, "scrub": "", "smart": []}
    helper = FakeHelper(events=[{"event": "scan", "sizes": {"zypper_cache": 5}, "notes": {"snapper": "3 snapshots now"}, "health": health}])
    svc = StorageService(cleaner(home, tmp_path), helper)
    r = wait(svc, svc.start("scan"))["result"]
    assert r["rootSizes"] == {"zypper_cache": 5} and r["rootNotes"] == {"snapper": "3 snapshots now"} and r["health"] == health


# ---- helper: new openSUSE actions and health parsing
BTRFS_USAGE = """Overall:
    Device size:                 500107862016
    Device allocated:            120000000000
    Device unallocated:          380107862016
    Used:                        100000000000
    Free (estimated):            390000000000      (min: 200000000000)

Data,single: Size:110000000000, Used:95000000000 (86.36%)
   /dev/nvme0n1p3 110000000000
"""


def test_helper_parses_btrfs_usage_errors_and_scrub():
    h = load_helper()
    assert h.parse_btrfs_usage(BTRFS_USAGE) == {"size": 500107862016, "unallocated": 380107862016, "used": 100000000000, "free": 390000000000}
    assert h.parse_btrfs_usage("garbage") == {}
    assert h.count_device_errors("[/dev/x].write_io_errs    0\n[/dev/x].read_io_errs     3\n[/dev/x].flush_io_errs    0\n") == 1
    assert h.count_device_errors("") == 0
    assert h.scrub_summary("UUID: a\nScrub started:    Mon Nov 10 10:00:00 2026\nStatus:           finished\n") == "finished, started Mon Nov 10 10:00:00 2026"
    assert h.scrub_summary("no stats available") == ""


def test_helper_health_reads_btrfs_and_smart(monkeypatch):
    h = load_helper()
    monkeypatch.setattr(h, "find_bin", lambda *c: c[0])
    answers = {"show": (0, "", ""), "usage": (0, BTRFS_USAGE, ""), "stats": (0, "[/dev/x].write_io_errs 0\n", ""), "status": (0, "", ""),
               "--scan": (0, "/dev/nvme0 -d nvme # x\n/dev/sda -d sat # y\nweird line\n", ""), "-H": (0, "SMART overall-health self-assessment test result: PASSED", "")}
    monkeypatch.setattr(h, "run", lambda cmd, timeout=900: answers[next(a for a in cmd if a in answers)])
    out = h.health()
    assert out["btrfs"]["unallocated"] == 380107862016 and out["deviceErrors"] == 0 and out["scrub"] == ""
    assert out["smart"] == [{"device": "/dev/nvme0", "passed": True}, {"device": "/dev/sda", "passed": True}]


def test_helper_health_without_btrfs_or_smartctl(monkeypatch):
    h = load_helper()
    monkeypatch.setattr(h, "find_bin", lambda *c: None)
    assert h.health() == {"btrfs": {}, "deviceErrors": None, "scrub": "", "smart": []}


def test_helper_zypper_and_snapper_actions(monkeypatch, tmp_path):
    h = load_helper()
    calls = []
    monkeypatch.setattr(h, "find_bin", lambda *c: c[0])
    monkeypatch.setattr(h, "ZYPP_CACHE", str(tmp_path))
    monkeypatch.setattr(h, "run", lambda cmd, timeout=900: (calls.append(cmd), (0, "# | Type\n--+----\n0 | single\n1 | pre\n", ""))[1])
    assert h.a_zypper_cache(True, False)[0] == "ok" and calls == []                         # dry run runs nothing
    assert h.a_zypper_cache(False, False)[0] == "ok" and calls[-1][-2:] == ["clean", "--all"]
    assert "1 snapshots" in h.a_snapper(True, False)[1]
    calls.clear()
    assert h.a_snapper(False, False)[0] == "ok" and [c[-1] for c in calls] == ["list", "number", "empty-pre-post", "timeline"]
    assert h.a_zypper_kernels(True, False)[0] == "ok" and calls[-1][-2:] == ["purge-kernels", "--dry-run"]
    monkeypatch.setattr(h, "run", lambda cmd, timeout=900: (1, "", "no config"))
    assert h.a_snapper(False, False)[0] == "skipped" and h.a_zypper_cache(False, False)[0] == "failed"


def test_helper_allows_the_new_actions_only_by_name(monkeypatch, capsys, tmp_path):
    h = load_helper()
    monkeypatch.setattr(h, "LOCK", str(tmp_path / "lock"))
    monkeypatch.setattr(os, "geteuid", lambda: 0)
    assert {"zypper_cache", "zypper_kernels", "snapper"} <= set(h.ACTIONS) == set(h.HANDLERS)
    assert h.main(["clean", "zypper_cache; id"]) == 2
    capsys.readouterr()


def test_helper_client_translates_cancel(tmp_path):
    class P:
        stdout, returncode = iter(()), 126
        def wait(self): pass
        def terminate(self): pass
    client = HelperClient(popen=lambda *a, **k: P(), problem=lambda: None)
    with pytest.raises(StorageError, match="cancelled"):
        client.run(["scan"], lambda e: None, threading.Event())


def test_helper_snapshot_count_ignores_header_rule_and_current_row(monkeypatch):
    h = load_helper()
    table = "# | Type   | Pre #\n--+--------+------\n0 | single |\n1 | single |\n2 | pre    |\n"
    monkeypatch.setattr(h, "run", lambda cmd, timeout=900: (0, table, ""))
    assert h.snapshot_count("/usr/bin/snapper") == 2
    monkeypatch.setattr(h, "run", lambda cmd, timeout=900: (1, "", ""))
    assert h.snapshot_count("/usr/bin/snapper") is None
