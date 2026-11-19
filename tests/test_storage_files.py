import os
import subprocess

import pytest

from core.storage_files import FileAccess, FileAccessError


@pytest.fixture
def box(tmp_path):
    home, data = tmp_path / "home", tmp_path / "data"
    for d in (home / "Documents", home / ".ssh", home / ".local/share/nova", home / ".local/share/Trash/files", data / "movies"):
        d.mkdir(parents=True)
    (home / "Documents" / "big.iso").write_bytes(b"x" * 3_000_000)
    (home / "Documents" / "small.txt").write_text("hi")
    (home / ".ssh" / "id_ed25519").write_text("secret")
    (home / ".local/share/nova" / "nova.db").write_text("db")
    (home / ".local/share/Trash/files" / "trashed.bin").write_bytes(b"t" * 5_000_000)
    (data / "movies" / "film.mkv").write_bytes(b"m" * 4_000_000)
    return home, data, FileAccess(home=home, mounts=["/", "/boot/efi", str(data)])


def test_roots_are_home_and_data_drives_only(box):
    home, data, files = box
    assert files.roots() == [str(home), str(data)]


def test_paths_outside_the_roots_or_invalid_are_refused(box, tmp_path):
    home, _, files = box
    for bad in ("/etc", str(tmp_path / "elsewhere"), str(home / ".." / "elsewhere"), "", None, "a\0b"):
        with pytest.raises(FileAccessError):
            files.resolve(bad)
    assert files.resolve(str(home / "Documents")) == home / "Documents"


def test_a_symlink_is_never_followed_out_of_the_roots(box, tmp_path):
    home, _, files = box
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "keep").write_text("x")
    (home / "link").symlink_to(outside)
    with pytest.raises(FileAccessError):
        files.resolve(str(home / "link" / "keep"))               # a folder symlink leads outside: refused
    assert files.resolve(str(home / "link")) == home / "link"    # the link itself is just a name in home
    assert files.delete([str(home / "link")], "permanent")["done"] == [str(home / "link")]
    assert (outside / "keep").exists()                           # only the link was removed


def test_protected_places_cannot_be_deleted(box):
    home, data, files = box
    res = files.delete([str(home), str(data), str(home / ".ssh"), str(home / ".ssh" / "id_ed25519"), str(home / ".local/share/nova")], "permanent")
    assert res["done"] == [] and len(res["failed"]) == 5 and all("Protected" in f["reason"] for f in res["failed"])
    assert (home / ".ssh" / "id_ed25519").exists() and (home / ".local/share/nova/nova.db").exists()


def test_permanent_delete_files_and_folders_reports_freed(box):
    home, _, files = box
    res = files.delete([str(home / "Documents" / "big.iso"), str(home / "Documents"), str(home / "Documents" / "gone")], "permanent")
    assert len(res["done"]) == 2 and res["freed"] >= 3_000_000 and "no longer exists" in res["failed"][0]["reason"]
    assert not (home / "Documents").exists()


def test_trash_uses_gio_with_a_fixed_argv(box, monkeypatch):
    home, _, _ = box
    calls = []

    def run(argv, **kw):
        calls.append(argv)
        return subprocess.CompletedProcess(argv, 0, "", "")
    files = FileAccess(home=home, mounts=[], run=run)
    monkeypatch.setattr("core.storage_files.shutil.which", lambda n: "/usr/bin/gio")
    res = files.delete([str(home / "Documents" / "small.txt")], "trash")
    assert calls == [["gio", "trash", "--", str(home / "Documents" / "small.txt")]] and res["done"] and res["freed"] == 0


def test_trash_failures_and_missing_gio_are_friendly(box, monkeypatch):
    home, _, _ = box
    monkeypatch.setattr("core.storage_files.shutil.which", lambda n: "/usr/bin/gio")
    bad = FileAccess(home=home, mounts=[], run=lambda argv, **kw: subprocess.CompletedProcess(argv, 1, "", "gio: no trash\n"))
    res = bad.delete([str(home / "Documents" / "small.txt")], "trash")
    assert res["done"] == [] and "no trash" in res["failed"][0]["reason"]
    monkeypatch.setattr("core.storage_files.shutil.which", lambda n: None)
    with pytest.raises(FileAccessError, match="gio"):
        bad.delete([str(home / "Documents" / "small.txt")], "trash")


@pytest.mark.parametrize("paths,mode", [([], "permanent"), ("x", "permanent"), ([1], "permanent"), (["/a"] * 201, "permanent"), (["/a"], "shred")])
def test_delete_validates_its_request(box, paths, mode):
    with pytest.raises(FileAccessError):
        box[2].delete(paths, mode)


def test_largest_files_sorted_filtered_and_skipping_trash(box):
    home, _, files = box
    res = files.largest(str(home), min_mb=1, limit=10)
    assert [os.path.basename(f["path"]) for f in res["files"]] == ["big.iso"] and res["complete"]   # trash file is bigger but skipped
    assert files.largest(str(home), min_mb=0, limit=1)["files"][0]["path"].endswith("big.iso")
    assert files.largest(str(home), budget_s=-1)["complete"] is False


def test_largest_does_not_walk_into_symlinked_folders(box, tmp_path):
    home, _, files = box
    (home / "link").symlink_to(box[1])
    assert not any("film.mkv" in f["path"] for f in files.largest(str(home), min_mb=1)["files"])
    with pytest.raises(FileAccessError):
        files.largest(str(home / "Documents" / "small.txt"))


def test_browse_lists_a_folder_biggest_first_with_a_way_back(box):
    home, _, files = box
    top = files.browse(None)
    assert top["path"] == str(home) and top["parent"] is None and top["total"] > 3_000_000
    names = [e["name"] for e in top["entries"]]
    assert names.index("Documents") < names.index(".ssh") and next(e for e in top["entries"] if e["name"] == "Documents")["isDir"]
    inner = files.browse(str(home / "Documents"))
    assert inner["parent"] == str(home) and inner["entries"][0]["name"] == "big.iso" and not inner["entries"][0]["isDir"]
    with pytest.raises(FileAccessError):
        files.browse(str(home / "Documents" / "big.iso"))


def test_browse_reports_timeouts_and_missing_du(box):
    home, _, _ = box

    def slow(argv, **kw):
        raise subprocess.TimeoutExpired(argv, 1)

    def nodu(argv, **kw):
        raise FileNotFoundError()
    with pytest.raises(FileAccessError, match="too big"):
        FileAccess(home=home, mounts=[], run=slow).browse()
    with pytest.raises(FileAccessError, match="du"):
        FileAccess(home=home, mounts=[], run=nodu).browse()


# ---- through the API (what the page really calls)
def test_api_storage_endpoints_report_problems_in_plain_words(box):
    from core.api import build_dispatcher
    from core.db import Database
    from core.secrets import SecretStore
    home, data, files = box
    api = build_dispatcher(Database(":memory:"), files=files, secrets=SecretStore())
    assert api.call("storage.roots", {})["data"] == [str(home), str(data)]
    assert api.call("storage.largest", {"path": str(home), "minMb": 1})["data"]["files"][0]["path"].endswith("big.iso")
    refused = api.call("storage.browse", {"path": "/etc"})
    assert not refused["ok"] and "data drives" in refused["error"]
    assert not api.call("storage.delete", {"paths": "nope", "mode": "trash"})["ok"]
    res = api.call("storage.delete", {"paths": [str(home / ".ssh")], "mode": "permanent"})
    assert res["ok"] and res["data"]["done"] == [] and (home / ".ssh" / "id_ed25519").exists()
    assert not api.call("storage.openFolder", {"path": str(home / "Documents" / "missing")})["ok"]


def test_folders_that_contain_protected_places_or_drives_are_protected(box, tmp_path):
    home, data, files = box
    for folder in (home / ".local", home / ".local/share"):
        assert files.is_protected(folder), folder
    (home / ".local/share/nova/nova.db").write_text("db")
    res = files.delete([str(home / ".local/share"), str(home / ".local")], "permanent")
    assert res["done"] == [] and (home / ".local/share/nova/nova.db").exists() and (home / ".ssh/id_ed25519").exists()
    nested = home / "Data"
    nested.mkdir()
    holder = FileAccess(home=home, mounts=["/", str(nested / "disk")])
    assert holder.is_protected(nested)                          # contains a mounted drive: rmtree would reach into it
    assert not files.is_protected(home / "Documents")
