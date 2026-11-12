import os

import pytest

from core.vault import Vault, VaultError
from core.vault_files import VaultFiles


@pytest.fixture
def vf(tmp_path):
    mnt = tmp_path / "mnt"
    (mnt / "docs").mkdir(parents=True)
    (mnt / "docs" / "a.txt").write_text("hello")
    (mnt / "pic.png").write_bytes(b"\x89PNG....")
    (mnt / "bin.dat").write_bytes(b"\0\1\2")
    (tmp_path / "secret.txt").write_text("outside")
    os.symlink(tmp_path / "secret.txt", mnt / "link.txt")
    state = {"mounted": True, "spawn": []}
    v = Vault(tmp_path / "enc", mnt, ismount=lambda p: state["mounted"], spawn=lambda a, cwd=None: state["spawn"].append(a))
    f = VaultFiles(v)
    f.state = state
    return f


def test_list_orders_folders_first_and_hides_dotfiles(vf):
    out = vf.list("")
    assert [i["name"] for i in out["items"]][0] == "docs" and out["parent"] is None
    assert {i["name"]: i["kind"] for i in out["items"]}["pic.png"] == "image"
    assert vf.list("docs")["parent"] == ""


@pytest.mark.parametrize("rel", ["../", "..", "docs/../../", "/etc", "link.txt"])
def test_cannot_escape_the_vault(vf, rel):
    with pytest.raises(VaultError):
        vf.list(rel) if rel != "link.txt" else vf.preview(rel)


def test_locked_vault_serves_nothing(vf):
    vf.state["mounted"] = False
    with pytest.raises(VaultError, match="locked"):
        vf.list("")


def test_previews(vf):
    assert vf.preview("docs/a.txt")["text"] == "hello"
    assert vf.preview("pic.png")["dataUrl"].startswith("data:image/png;base64,")
    assert vf.preview("bin.dat")["kind"] == "none"


def test_open_uses_xdg_open_on_the_real_path(vf):
    vf.open("docs/a.txt")
    assert vf.state["spawn"][0][0] == "xdg-open" and vf.state["spawn"][0][1].endswith("docs/a.txt")


def test_mkdir_and_rename_never_overwrite(vf):
    vf.mkdir("", "new")
    with pytest.raises(VaultError, match="exists"):
        vf.mkdir("", "new")
    with pytest.raises(VaultError, match="exists"):
        vf.rename("new", "docs")
    vf.rename("new", "renamed")
    assert "renamed" in [i["name"] for i in vf.list("")["items"]]
    for bad in ["", "..", "a/b"]:
        with pytest.raises(VaultError):
            vf.mkdir("", bad)
    with pytest.raises(VaultError):
        vf.rename("", "x")


def test_delete_file_and_folder_never_follows_symlink(vf, tmp_path):
    vf.delete("docs")
    assert not (tmp_path / "mnt" / "docs").exists()
    vf.delete("link.txt")                                    # removes the link itself, not what it points to
    assert (tmp_path / "secret.txt").read_text() == "outside"
    with pytest.raises(VaultError):
        vf.delete("")
    with pytest.raises(VaultError):
        vf.delete("../secret.txt")


def test_import_copies_without_overwriting_and_can_move(vf, tmp_path):
    src = tmp_path / "in" / "a.txt"
    src.parent.mkdir()
    src.write_text("new")
    r = vf.import_files("docs", [str(src)])
    assert r["added"] == 1 and (tmp_path / "mnt" / "docs" / "a.txt").read_text() == "hello"      # original kept
    assert (tmp_path / "mnt" / "docs" / "a (2).txt").read_text() == "new" and src.exists()
    vf.import_files("", [str(src)], remove_originals=True)
    assert not src.exists()
    assert vf.import_files("", [str(tmp_path / "mnt" / "docs")])["skipped"] == 1                 # already inside


def test_export_outside_only(vf, tmp_path):
    out = tmp_path / "out"
    out.mkdir()
    r = vf.export(["docs", "bin.dat"], str(out))
    assert r["exported"] == 2 and (out / "docs" / "a.txt").read_text() == "hello"
    with pytest.raises(VaultError, match="outside"):
        vf.export(["bin.dat"], str(tmp_path / "mnt" / "docs"))
