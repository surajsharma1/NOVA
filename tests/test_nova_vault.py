import json
import os

import pytest

import core.nova_vault as nv
from core.nova_vault import NovaVault
from core.vault import MAX_FAILS, VaultError

PW = "correct horse battery"
FAST = 1 << 14


@pytest.fixture(autouse=True)
def small_chunks(monkeypatch):
    monkeypatch.setattr(nv, "CHUNK", 1024)     # exercise multi-chunk files without megabytes of data


class Env:
    def __init__(self, tmp_path):
        self.tmp = tmp_path
        self.t = 1000.0
        self.spawned = []
        self.folder = tmp_path / "vault"
        self.v = NovaVault.create(self.folder, PW, kdf_n=FAST, clock=lambda: self.t, spawn=lambda argv, cwd=None: self.spawned.append(argv),
                                  runtime_dir=str(tmp_path / "run"))
        self.v.unlock(PW)

    def src(self, name, data):
        p = self.tmp / "src" / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
        return str(p)


@pytest.fixture
def env(tmp_path):
    return Env(tmp_path)


def names(listing):
    return [i["name"] for i in listing["items"]]


def test_create_then_unlock_and_lock(tmp_path):
    v = NovaVault.create(tmp_path / "v", PW, kdf_n=FAST)
    assert v.exists and v.status()["state"] == "locked"
    assert v.unlock(PW)["state"] == "unlocked"
    assert v.lock()["state"] == "locked"
    with pytest.raises(VaultError, match="locked"):
        v.list()


def test_wrong_password_and_lockout(env):
    env.v.lock()
    for _ in range(MAX_FAILS):
        with pytest.raises(VaultError, match="Wrong password"):
            env.v.unlock("not the password")
    with pytest.raises(VaultError, match="Too many"):
        env.v.unlock(PW)
    env.t += 61
    assert env.v.unlock(PW)["mounted"]


def test_refuses_weak_or_existing(tmp_path):
    with pytest.raises(VaultError, match="at least"):
        NovaVault.create(tmp_path / "a", "short", kdf_n=FAST)
    NovaVault.create(tmp_path / "b", PW, kdf_n=FAST)
    with pytest.raises(VaultError, match="already a vault"):
        NovaVault.create(tmp_path / "b", PW, kdf_n=FAST)
    (tmp_path / "c").mkdir()
    (tmp_path / "c" / "mine.txt").write_text("x")
    with pytest.raises(VaultError, match="empty folder"):
        NovaVault.create(tmp_path / "c", PW, kdf_n=FAST)


def test_import_list_preview_export_roundtrip(env, tmp_path):
    big = os.urandom(5000)      # five chunks
    env.v.import_files("", [env.src("notes.txt", b"hello vault"), env.src("big.bin", big), env.src("empty.txt", b"")])
    listing = env.v.list()
    assert names(listing) == ["big.bin", "empty.txt", "notes.txt"]
    assert env.v.preview("notes.txt")["text"] == "hello vault"
    assert env.v.preview("empty.txt")["text"] == ""
    out = tmp_path / "out"
    out.mkdir()
    r = env.v.export(["big.bin", "notes.txt", "empty.txt"], str(out))
    assert r["exported"] == 3 and not r["errors"]
    assert (out / "big.bin").read_bytes() == big and (out / "notes.txt").read_bytes() == b"hello vault" and (out / "empty.txt").read_bytes() == b""


def test_nothing_readable_on_disk(env):
    env.v.import_files("", [env.src("secret-plans.txt", b"launch codes: 0000 0000")])
    env.v.mkdir("", "Taxes 2026")
    blob = b"".join(p.read_bytes() for p in env.folder.rglob("*") if p.is_file())
    assert b"launch codes" not in blob and b"secret-plans" not in blob and b"Taxes" not in blob
    assert all("secret" not in str(p) and "Taxes" not in str(p) for p in env.folder.rglob("*"))


def test_survives_lock_and_relock(env):
    env.v.import_files("", [env.src("a.txt", b"persist")])
    env.v.mkdir("", "docs")
    env.v.lock()
    env.v.unlock(PW)
    assert names(env.v.list()) == ["docs", "a.txt"] and env.v.preview("a.txt")["text"] == "persist"


def test_folders_import_recursively_without_overwriting(env):
    root = env.tmp / "photos"
    (root / "trip").mkdir(parents=True)
    (root / "trip" / "a.txt").write_bytes(b"1")
    (root / "b.txt").write_bytes(b"2")
    r = env.v.import_files("", [str(root)])
    assert r["added"] == 2
    r2 = env.v.import_files("", [str(root)])         # again: both copies exist
    assert names(env.v.list()) == ["photos", "photos (2)"]
    assert names(env.v.list("photos")) == ["trip", "b.txt"]
    assert r2["added"] == 2


def test_same_file_twice_is_renamed_not_replaced(env):
    p = env.src("x.txt", b"one")
    env.v.import_files("", [p])
    env.v.import_files("", [p])
    assert names(env.v.list()) == ["x (2).txt", "x.txt"]


def test_remove_originals_only_after_success(env):
    p = env.src("move.txt", b"moved")
    env.v.import_files("", [p], remove_originals=True)
    assert not os.path.exists(p) and env.v.preview("move.txt")["text"] == "moved"


def test_rename_mkdir_delete(env):
    env.v.import_files("", [env.src("a.txt", b"a")])
    env.v.mkdir("", "dir")
    with pytest.raises(VaultError, match="already exists"):
        env.v.mkdir("", "dir")
    env.v.rename("a.txt", "b.txt")
    with pytest.raises(VaultError, match="already exists"):
        env.v.rename("b.txt", "dir")
    env.v.import_files("dir", [env.src("deep.txt", b"deep")])
    blobs_before = len(list((env.folder / "data").iterdir()))
    env.v.delete("dir")
    assert names(env.v.list()) == ["b.txt"]
    assert len(list((env.folder / "data").iterdir())) == blobs_before - 1
    with pytest.raises(VaultError):
        env.v.delete("")


@pytest.mark.parametrize("rel", ["../x", "a/../../x", "/../x"])
def test_cannot_escape(env, rel):
    with pytest.raises(VaultError):
        env.v.list(rel)


@pytest.mark.parametrize("bad", ["", " ", ".", "..", "a/b", "x\0y"])
def test_bad_names(env, bad):
    with pytest.raises(VaultError):
        env.v.mkdir("", bad)


def test_tampered_blob_is_detected(env):
    env.v.import_files("", [env.src("a.txt", b"x" * 3000)])
    blob = next((env.folder / "data").iterdir())
    raw = bytearray(blob.read_bytes())
    raw[40] ^= 0xFF
    blob.write_bytes(bytes(raw))
    with pytest.raises(VaultError, match="integrity"):
        env.v.preview("a.txt")


def test_truncated_blob_is_detected(env):
    env.v.import_files("", [env.src("a.txt", b"y" * 3000)])
    blob = next((env.folder / "data").iterdir())
    blob.write_bytes(blob.read_bytes()[:1500])
    with pytest.raises(VaultError):
        env.v.preview("a.txt")


def test_swapping_blobs_between_files_is_detected(env):
    env.v.import_files("", [env.src("a.txt", b"AAAA"), env.src("b.txt", b"BBBB")])
    a, b = sorted((env.folder / "data").iterdir())
    a_bytes, b_bytes = a.read_bytes(), b.read_bytes()
    a.write_bytes(b_bytes)
    b.write_bytes(a_bytes)
    with pytest.raises(VaultError):
        env.v.preview("a.txt")


def test_tampered_index_or_header_is_refused(env):
    env.v.lock()
    idx = env.folder / "index.bin"
    raw = bytearray(idx.read_bytes())
    raw[30] ^= 1
    idx.write_bytes(bytes(raw))
    with pytest.raises(VaultError, match="index"):
        env.v.unlock(PW)
    h = json.loads((env.folder / "nova-vault.json").read_text())
    h["kdf"]["n"] = 1 << 30                       # a hostile header must not make us allocate gigabytes
    (env.folder / "nova-vault.json").write_text(json.dumps(h))
    with pytest.raises(VaultError, match="damaged"):
        env.v.unlock(PW)


def test_change_password(env):
    env.v.import_files("", [env.src("a.txt", b"keep")])
    with pytest.raises(VaultError, match="wrong"):
        env.v.change_password("nope nope nope", "another password")
    env.v.change_password(PW, "another password")
    env.v.lock()
    with pytest.raises(VaultError, match="Wrong password"):
        env.v.unlock(PW)
    env.v.unlock("another password")
    assert env.v.preview("a.txt")["text"] == "keep"


def test_open_decrypts_to_private_temp_and_saves_edits_on_lock(env):
    env.v.import_files("", [env.src("doc.txt", b"original")])
    env.v.open("doc.txt")
    path = env.spawned[-1][1]
    assert env.spawned[-1][0] == "xdg-open" and open(path, "rb").read() == b"original"
    assert oct(os.stat(os.path.dirname(os.path.dirname(path))).st_mode & 0o777) == "0o700"
    with open(path, "wb") as f:
        f.write(b"edited elsewhere")
    os.utime(path, ns=(os.stat(path).st_atime_ns, os.stat(path).st_mtime_ns + 5_000_000_000))
    env.v.lock()
    assert not os.path.exists(path)                  # temporary decrypted copy is gone
    env.v.unlock(PW)
    assert env.v.preview("doc.txt")["text"] == "edited elsewhere"


def test_unedited_open_copy_is_just_removed(env):
    env.v.import_files("", [env.src("doc.txt", b"same")])
    env.v.open("doc.txt")
    path = env.spawned[-1][1]
    env.v.lock()
    assert not os.path.exists(path)
    env.v.unlock(PW)
    assert env.v.preview("doc.txt")["text"] == "same"


def test_orphan_blobs_are_collected_on_unlock(env):
    stray = env.folder / "data" / "deadbeef"
    stray.write_bytes(b"left by a crash")
    (env.folder / "data" / "x.tmp").write_bytes(b"half written")
    env.v.lock()
    env.v.unlock(PW)
    assert not stray.exists() and not (env.folder / "data" / "x.tmp").exists()


def test_import_refuses_vault_own_folder_and_export_into_it(env, tmp_path):
    r = env.v.import_files("", [str(env.folder)])
    assert r["added"] == 0 and r["skipped"] == 1
    env.v.import_files("", [env.src("a.txt", b"a")])
    with pytest.raises(VaultError, match="outside"):
        env.v.export(["a.txt"], str(env.folder / "data"))


def test_encrypted_image_preview(env):
    png = b"\x89PNG\r\n\x1a\n" + b"0" * 50
    env.v.import_files("", [env.src("pic.png", png)])
    p = env.v.preview("pic.png")
    assert p["kind"] == "image" and p["dataUrl"].startswith("data:image/png;base64,")
