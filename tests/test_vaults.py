import json
from types import SimpleNamespace as R

import pytest

from core.vault import VaultError
from core.vaults import VaultRegistry

PW = "correct horse battery"


class FakeSettings:
    def __init__(self, **kv):
        self.d = dict(kv)

    def get(self, k):
        return self.d.get(k, "")

    def set(self, k, v):
        self.d[k] = str(v)


def make(tmp_path, settings=None, roots=()):
    return VaultRegistry(settings or FakeSettings(), which=lambda n: f"/usr/bin/{n}", data_dir=tmp_path / "data", spawn=lambda a, cwd=None: None,
                         search_roots=list(roots), runtime_dir=str(tmp_path / "run"), kdf_n=1 << 14)


def cryfs_dir(path):
    path.mkdir(parents=True)
    (path / "cryfs.config").write_text("x")
    return str(path)


def test_starts_empty_and_creates_encrypted_vaults_with_separate_passwords(tmp_path):
    reg = make(tmp_path)
    assert reg.list() == {"vaults": []}
    a = reg.create_nova("Work", "", PW)
    b = reg.create_nova("Family", str(tmp_path / "fam"), "another long password")
    assert a["id"] != b["id"] and a["kind"] == "nova" and a["state"] == "locked"
    assert [v["name"] for v in reg.list()["vaults"]] == ["Work", "Family"]
    with pytest.raises(VaultError, match="Wrong password"):
        reg.unlock(b["id"], PW)                       # one vault's password never opens another
    assert reg.unlock(a["id"], PW)["mounted"]
    assert not reg.status(b["id"])["mounted"]


def test_files_roundtrip_through_registry_and_persist_across_restart(tmp_path):
    st = FakeSettings()
    reg = make(tmp_path, st)
    v = reg.create_nova("Docs", "", PW)
    reg.unlock(v["id"], PW)
    reg.files(v["id"]).mkdir("", "taxes")
    reg.lock(v["id"])
    again = make(tmp_path, st)                        # a new process reading the same settings
    assert [x["name"] for x in again.list()["vaults"]] == ["Docs"]
    again.unlock(v["id"], PW)
    assert [i["name"] for i in again.files(v["id"]).list()["items"]] == ["taxes"]


def test_settings_never_hold_a_password(tmp_path):
    st = FakeSettings()
    reg = make(tmp_path, st)
    reg.unlock(reg.create_nova("X", "", PW)["id"], PW)
    assert PW not in json.dumps(st.d)


def test_cryfs_vaults_are_added_with_their_own_mounts(tmp_path):
    reg = make(tmp_path)
    a = reg.add_cryfs("Old", cryfs_dir(tmp_path / "a" / ".vault"))
    b = reg.add_cryfs("Older", cryfs_dir(tmp_path / "b" / ".vault"))
    assert a["kind"] == "cryfs" and a["mount"] != b["mount"] and a["installed"]
    with pytest.raises(VaultError, match="isn't a CryFS"):
        reg.add_cryfs("Nope", str(tmp_path))
    with pytest.raises(VaultError, match="already uses"):
        reg.add_cryfs("Dup", str(tmp_path / "a" / ".vault"))


def test_legacy_single_vault_is_adopted(tmp_path):
    d = cryfs_dir(tmp_path / "mnt" / "Private" / ".vault")
    reg = make(tmp_path, FakeSettings(vault_dir=d, vault_mount=str(tmp_path / "Private")))
    (v,) = reg.list()["vaults"]
    assert v["kind"] == "cryfs" and v["vault"] == d and v["mount"] == str(tmp_path / "Private") and v["name"] == "Private"


def test_first_run_discovers_existing_vaults_and_discover_skips_known(tmp_path):
    cryfs_dir(tmp_path / "docs" / "x" / ".sec")
    reg = make(tmp_path, roots=[str(tmp_path / "docs")])
    assert len(reg.list()["vaults"]) == 1
    assert reg.discover() == {"found": []}
    cryfs_dir(tmp_path / "docs" / "y" / ".more")
    assert [f["folder"] for f in reg.discover()["found"]] == [str(tmp_path / "docs" / "y" / ".more")]


def test_empty_first_run_does_not_rescan_every_time(tmp_path):
    st = FakeSettings()
    reg = make(tmp_path, st, roots=[str(tmp_path / "docs")])
    assert reg.list()["vaults"] == []
    cryfs_dir(tmp_path / "docs" / "late" / ".v")
    assert make(tmp_path, st, roots=[str(tmp_path / "docs")]).list()["vaults"] == []   # only the explicit scan finds it


def test_rename_remove_and_forgetting_keeps_data(tmp_path):
    reg = make(tmp_path)
    v = reg.create_nova("A", "", PW)
    assert reg.rename(v["id"], "  Renamed   vault ")["name"] == "Renamed vault"
    reg.unlock(v["id"], PW)
    with pytest.raises(VaultError, match="Lock the vault"):
        reg.remove(v["id"])
    reg.lock(v["id"])
    assert reg.remove(v["id"]) == {"vaults": []}
    assert (tmp_path / "data" / "vaults" / v["id"] / "nova-vault.json").exists()      # data untouched
    with pytest.raises(VaultError, match="doesn't exist"):
        reg.status(v["id"])


def test_two_vaults_cannot_share_a_folder(tmp_path):
    reg = make(tmp_path)
    reg.create_nova("A", str(tmp_path / "same"), PW)
    with pytest.raises(VaultError, match="already uses|already a vault"):
        reg.create_nova("B", str(tmp_path / "same"), PW)


def test_set_location_is_validated_and_rolled_back(tmp_path):
    reg = make(tmp_path)
    a = reg.add_cryfs("A", cryfs_dir(tmp_path / "a" / ".v"), str(tmp_path / "ma"))
    b = reg.add_cryfs("B", cryfs_dir(tmp_path / "b" / ".v"), str(tmp_path / "mb"))
    with pytest.raises(VaultError, match="already uses"):
        reg.set_location(b["id"], str(tmp_path / "b" / ".v"), str(tmp_path / "ma"))
    assert reg.status(b["id"])["mount"] == str(tmp_path / "mb")
    assert reg.set_location(a["id"], str(tmp_path / "a" / ".v"), str(tmp_path / "ma2"))["mount"] == str(tmp_path / "ma2")


def test_change_password_only_for_nova(tmp_path):
    reg = make(tmp_path)
    n = reg.create_nova("N", "", PW)
    c = reg.add_cryfs("C", cryfs_dir(tmp_path / "c" / ".v"))
    reg.change_password(n["id"], PW, "a brand new password")
    reg.unlock(n["id"], "a brand new password")
    with pytest.raises(VaultError, match="CryFS"):
        reg.change_password(c["id"], "a", "b")


def test_close_locks_builtin_vaults(tmp_path):
    reg = make(tmp_path)
    a, b = reg.create_nova("A", "", PW), reg.create_nova("B", "", PW)
    reg.unlock(a["id"], PW)
    reg.unlock(b["id"], PW)
    reg.close()
    assert not reg.status(a["id"])["mounted"] and not reg.status(b["id"])["mounted"]
