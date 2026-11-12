import os

import pytest

from core.bridge import ApiError
from core.fs_browse import FolderBrowser


@pytest.fixture
def home(tmp_path):
    for d in ("Documents/Work/alpha", "Documents/Work/beta", "code/my-app/node_modules/dep/alpha", ".secret/alpha", "Downloads"):
        (tmp_path / d).mkdir(parents=True)
    (tmp_path / "Documents" / "note.txt").write_text("x")
    return tmp_path


def test_lists_folders_only_sorted_and_counts_files(home):
    r = FolderBrowser(home).list(str(home / "Documents"))
    assert [f["name"] for f in r["folders"]] == ["Work"] and r["fileCount"] == 1
    assert r["parent"] == str(home)


def test_blank_path_is_home_and_hidden_folders_are_optional(home):
    b = FolderBrowser(home)
    names = [f["name"] for f in b.list("")["folders"]]
    assert ".secret" not in names and "Documents" in names
    assert ".secret" in [f["name"] for f in b.list("", hidden=True)["folders"]]
    assert b.list("")["parent"] is None                       # cannot climb above home


def test_cannot_leave_home_even_with_dotdot_or_symlink(home, tmp_path_factory):
    outside = tmp_path_factory.mktemp("outside")
    os.symlink(outside, home / "escape")
    b = FolderBrowser(home)
    for bad in ("/etc", str(home / ".." / ".."), str(home / "escape"), "/root"):
        with pytest.raises(ApiError):
            b.list(bad)


def test_errors_are_friendly(home):
    with pytest.raises(ApiError, match="isn't a folder"):
        FolderBrowser(home).list(str(home / "Documents" / "note.txt"))
    with pytest.raises(ApiError):
        FolderBrowser(home).list("bad\0path")


def test_search_finds_nested_folders_and_skips_junk(home):
    r = FolderBrowser(home).search("alpha")["results"]
    assert [x["path"] for x in r] == [str(home / "Documents/Work/alpha")]     # not node_modules, not hidden
    assert FolderBrowser(home).search("  ")["results"] == []
    assert len(FolderBrowser(home).search("alpha", hidden=True)["results"]) == 2


def test_places_include_existing_standard_folders(home):
    names = [p["name"] for p in FolderBrowser(home).places()]
    assert names[0] == "Home" and "Documents" in names and "Videos" not in names


def test_api_endpoints():
    from core.api import build_dispatcher
    from core.db import Database
    api = build_dispatcher(Database(":memory:"))
    r = api.call("fs.list", {})
    assert r["ok"] and r["data"]["path"] and r["data"]["places"]
    assert api.call("fs.list", {"path": "/etc"})["ok"] is False


def test_files_are_listed_only_when_asked(home):
    docs = str(home / "Documents")
    assert "files" not in FolderBrowser(home).list(docs)
    r = FolderBrowser(home).list(docs, files=True)
    assert r["files"] == [{"name": "note.txt", "path": str(home / "Documents" / "note.txt"), "size": 1}]
