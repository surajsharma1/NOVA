"""NOVA's own encrypted vault: for people who don't use CryFS. Everything is encrypted before it touches the disk.

On disk (a plain folder you can back up or copy; it reveals no names, folder structure or contents):
    nova-vault.json   header: random id, scrypt settings + salt, and the master key wrapped (AES-256-GCM) with a key
                      derived from your password. Wrong password -> the wrapped key fails to authenticate.
    index.bin         the encrypted table of contents (names, folders, sizes, dates).
    data/<random>     one encrypted blob per file, written in 1 MiB authenticated chunks (a truncated or tampered
                      blob is detected, never silently returned).
Keys: random 256-bit master key; the index key and each file's key are derived from it with HKDF, so no key is ever reused.
The password and master key live only in memory while unlocked. There is NO recovery: forget the password, lose the data.

Paths in the API are relative to the vault root ("a/b/c.txt"); '..' is rejected, and nothing is ever overwritten."""
import base64
import json
import os
import secrets
import shutil
import stat as stat_mod
import tempfile
import threading
import time
from pathlib import Path

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.hashes import SHA256
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt

from core import system
from core.vault import LOCKOUT_S, MAX_FAILS, VaultError
from core.vault_files import IMAGE_TYPES, MAX_ENTRIES, MAX_IMAGE, MAX_TEXT, kind_of, valid_name

FORMAT, VERSION = "nova-vault", 1
HEADER, INDEX, DATA = "nova-vault.json", "index.bin", "data"
CHUNK = 1 << 20
FINAL = 0x80000000                        # top bit of a chunk's length field: "this is the last chunk"
KDF_N, KDF_R, KDF_P = 1 << 17, 8, 1       # ~128 MiB, ~0.25 s on a modern laptop
MIN_PASSWORD = 8
ROOT = "root"
MAX_ERRORS = 20


def _b64(b: bytes) -> str:
    return base64.b64encode(b).decode()


def _unb64(s: str) -> bytes:
    return base64.b64decode(s.encode(), validate=True)


def check_password(password, *, new: bool = False) -> str:
    if not isinstance(password, str) or not password or len(password) > 1024 or "\0" in password:
        raise VaultError("Enter your password")
    if new and len(password) < MIN_PASSWORD:
        raise VaultError(f"Use at least {MIN_PASSWORD} characters for the password")
    return password


def _kek(password: str, salt: bytes, n: int, r: int, p: int) -> bytes:
    return Scrypt(salt=salt, length=32, n=n, r=r, p=p).derive(password.encode())


def _hkdf(master: bytes, info: bytes) -> bytes:
    return HKDF(algorithm=SHA256(), length=32, salt=None, info=info).derive(master)


def _atomic_write(path: str, data: bytes) -> None:
    tmp = f"{path}.tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _read_header(folder: str) -> dict:
    try:
        with open(os.path.join(folder, HEADER), "r", encoding="utf-8") as f:
            h = json.load(f)
        kdf = h["kdf"]
        ok = (h["format"] == FORMAT and h["version"] == VERSION and kdf["name"] == "scrypt"
              and isinstance(h["id"], str) and 14 <= kdf["n"].bit_length() - 1 <= 20 and kdf["n"] & (kdf["n"] - 1) == 0
              and 1 <= kdf["r"] <= 16 and 1 <= kdf["p"] <= 4)
        if not ok:
            raise ValueError
        _unb64(kdf["salt"]); _unb64(h["key"]["nonce"]); _unb64(h["key"]["ct"])
        return h
    except FileNotFoundError:
        raise VaultError("This folder doesn't contain a NOVA vault")
    except (OSError, ValueError, KeyError, TypeError):
        raise VaultError("The vault header is damaged or from a newer NOVA")


class NovaVault:
    kind = "nova"

    def __init__(self, folder, clock=time.monotonic, spawn=system.spawn, runtime_dir=None, name: str = ""):
        self.folder = os.path.abspath(os.path.expanduser(str(folder)))
        self.name = name
        self._clock, self._spawn = clock, spawn
        self._runtime = runtime_dir
        self._lock = threading.RLock()
        self._master = b""
        self._id = ""
        self._nodes: dict = {}
        self._kids: dict = {}
        self._opened: dict = {}            # node id -> (temp path, mtime_ns when extracted)
        self._fails, self._locked_until = 0, 0.0
        self._error = self._notice = ""

    # ------------------------------------------------------------ creating / status
    @classmethod
    def create(cls, folder, password, *, kdf_n: int = KDF_N, **kw) -> "NovaVault":
        check_password(password, new=True)
        v = cls(folder, **kw)
        os.makedirs(v.folder, mode=0o700, exist_ok=True)
        if os.path.exists(os.path.join(v.folder, HEADER)):
            raise VaultError("There is already a vault in that folder")
        if any(os.scandir(v.folder)):
            raise VaultError("Choose an empty folder for the new vault")
        vid, salt, master = secrets.token_hex(8), os.urandom(16), os.urandom(32)
        nonce = os.urandom(12)
        wrapped = AESGCM(_kek(password, salt, kdf_n, KDF_R, KDF_P)).encrypt(nonce, master, f"nova-vault/key/{vid}".encode())
        header = {"format": FORMAT, "version": VERSION, "id": vid,
                  "kdf": {"name": "scrypt", "n": kdf_n, "r": KDF_R, "p": KDF_P, "salt": _b64(salt)},
                  "key": {"nonce": _b64(nonce), "ct": _b64(wrapped)}}
        os.makedirs(os.path.join(v.folder, DATA), mode=0o700, exist_ok=True)
        v._master, v._id = master, vid
        v._nodes = {ROOT: {"n": "", "p": None, "d": True, "s": 0, "m": int(time.time()), "b": None}}
        v._reindex()
        v._save_index()
        _atomic_write(os.path.join(v.folder, HEADER), json.dumps(header).encode())   # last: only now is it a vault
        v._master, v._id, v._nodes, v._kids = b"", "", {}, {}
        return v

    @property
    def exists(self) -> bool:
        return os.path.isfile(os.path.join(self.folder, HEADER))

    @property
    def unlocked(self) -> bool:
        return bool(self._master)

    def status(self) -> dict:
        wait = max(0, int(self._locked_until - self._clock()))
        state = "unlocked" if self.unlocked else "error" if self._error else "locked"
        return {"installed": True, "exists": self.exists, "mounted": self.unlocked, "waitSeconds": wait, "state": state,
                "error": self._error if state == "error" else "", "notice": self._notice, "vault": self.folder, "mount": ""}

    # ------------------------------------------------------------ unlock / lock
    def unlock(self, password) -> dict:
        with self._lock:
            if self.unlocked:
                return self.status()
            if not self.exists:
                raise VaultError("Vault not found")
            wait = int(self._locked_until - self._clock())
            if wait > 0:
                raise VaultError(f"Too many wrong attempts. Try again in {wait}s.")
            check_password(password)
            h = _read_header(self.folder)
            kdf, key = h["kdf"], h["key"]
            kek = _kek(password, _unb64(kdf["salt"]), kdf["n"], kdf["r"], kdf["p"])
            try:
                master = AESGCM(kek).decrypt(_unb64(key["nonce"]), _unb64(key["ct"]), f"nova-vault/key/{h['id']}".encode())
            except InvalidTag:
                self._fails += 1
                if self._fails >= MAX_FAILS:
                    self._fails, self._locked_until = 0, self._clock() + LOCKOUT_S
                self._error = "Wrong password"
                raise VaultError("Wrong password")
            self._master, self._id = master, h["id"]
            try:
                self._load_index()
            except VaultError as e:
                self._master, self._id = b"", ""
                self._error = str(e)
                raise
            self._fails, self._error, self._notice = 0, "", ""
            self._collect_garbage()
            return self.status()

    def lock(self) -> dict:
        with self._lock:
            try:
                self._flush_opened()
            finally:
                self._master, self._id, self._nodes, self._kids = b"", "", {}, {}
                self._error = ""
            return self.status()

    def change_password(self, current, new) -> dict:
        """Re-wrap the master key under a new password. The data is not re-encrypted (and doesn't need to be)."""
        with self._lock:
            check_password(current)
            check_password(new, new=True)
            h = _read_header(self.folder)
            kdf = h["kdf"]
            try:
                master = AESGCM(_kek(current, _unb64(kdf["salt"]), kdf["n"], kdf["r"], kdf["p"])).decrypt(
                    _unb64(h["key"]["nonce"]), _unb64(h["key"]["ct"]), f"nova-vault/key/{h['id']}".encode())
            except InvalidTag:
                raise VaultError("The current password is wrong")
            salt, nonce = os.urandom(16), os.urandom(12)
            h["kdf"] = {"name": "scrypt", "n": KDF_N, "r": KDF_R, "p": KDF_P, "salt": _b64(salt)}
            h["key"] = {"nonce": _b64(nonce), "ct": _b64(AESGCM(_kek(new, salt, KDF_N, KDF_R, KDF_P)).encrypt(
                nonce, master, f"nova-vault/key/{h['id']}".encode()))}
            _atomic_write(os.path.join(self.folder, HEADER), json.dumps(h).encode())
            return self.status()

    def busy_files(self) -> list:
        return []

    def open_folder(self) -> None:
        raise VaultError("This vault is encrypted inside NOVA: use Export to take files out")

    # ------------------------------------------------------------ index
    def _require(self) -> None:
        if not self.unlocked:
            raise VaultError("The vault is locked")

    def _index_key(self) -> bytes:
        return _hkdf(self._master, b"nova-vault/index")

    def _load_index(self) -> None:
        try:
            raw = Path(self.folder, INDEX).read_bytes()
            if raw[:4] != b"NVI1":
                raise ValueError
            data = AESGCM(self._index_key()).decrypt(raw[4:16], raw[16:], f"nova-vault/index/{self._id}".encode())
            nodes = json.loads(data)["nodes"]
            if ROOT not in nodes:
                raise ValueError
        except (OSError, ValueError, KeyError, InvalidTag):
            raise VaultError("The vault index is damaged")
        self._nodes = nodes
        self._reindex()

    def _save_index(self) -> None:
        nonce = os.urandom(12)
        body = json.dumps({"v": 1, "nodes": self._nodes}, separators=(",", ":")).encode()
        ct = AESGCM(self._index_key()).encrypt(nonce, body, f"nova-vault/index/{self._id}".encode())
        _atomic_write(os.path.join(self.folder, INDEX), b"NVI1" + nonce + ct)

    def _reindex(self) -> None:
        self._kids = {}
        for nid, n in self._nodes.items():
            if n["p"] is not None:
                self._kids.setdefault(n["p"], {})[n["n"]] = nid

    def _collect_garbage(self) -> None:
        """Blobs the index doesn't know (a crash between writing a blob and saving the index) and leftover temp files."""
        live = {n["b"] for n in self._nodes.values() if n["b"]}
        try:
            for e in os.scandir(os.path.join(self.folder, DATA)):
                if e.name.endswith(".tmp") or (e.name not in live and e.is_file()):
                    os.unlink(e.path)
        except OSError:
            pass

    # ------------------------------------------------------------ path helpers
    def _walk(self, rel) -> str:
        if not isinstance(rel, str) or "\0" in rel or len(rel) > 4096:
            raise VaultError("That path isn't valid")
        nid = ROOT
        for part in rel.split("/"):
            if part in ("", "."):
                continue
            if part == "..":
                raise VaultError("That path is outside the vault")
            nid = self._kids.get(nid, {}).get(part)
            if nid is None:
                raise VaultError("That no longer exists")
        return nid

    def _rel(self, nid: str) -> str:
        parts = []
        while nid != ROOT:
            parts.append(self._nodes[nid]["n"])
            nid = self._nodes[nid]["p"]
        return "/".join(reversed(parts))

    def _unique(self, parent: str, name: str) -> str:
        taken = self._kids.get(parent, {})
        if name not in taken:
            return name
        stem, ext = os.path.splitext(name)
        i = 2
        while f"{stem} ({i}){ext}" in taken:
            i += 1
        return f"{stem} ({i}){ext}"

    def _add(self, parent: str, name: str, *, is_dir: bool, size: int = 0, blob=None, mtime=None) -> str:
        nid = secrets.token_hex(8)
        self._nodes[nid] = {"n": name, "p": parent, "d": is_dir, "s": size, "m": int(mtime if mtime is not None else time.time()), "b": blob}
        self._kids.setdefault(parent, {})[name] = nid
        return nid

    def _unlink_blobs(self, blobs) -> None:
        for b in blobs:
            try:
                os.unlink(os.path.join(self.folder, DATA, b))
            except OSError:
                pass

    # ------------------------------------------------------------ blob encryption (chunked, authenticated)
    def _blob_path(self, blob: str) -> str:
        return os.path.join(self.folder, DATA, blob)

    def _encrypt_to_blob(self, src) -> tuple:
        """Encrypt a binary stream into a new blob file; returns (blob id, plaintext size)."""
        blob = secrets.token_hex(16)
        aead = AESGCM(_hkdf(self._master, b"nova-vault/file/" + blob.encode()))
        prefix, size, i = os.urandom(8), 0, 0
        path = self._blob_path(blob)
        tmp = path + ".tmp"
        try:
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "wb") as out:
                out.write(b"NVB1" + prefix)
                chunk = src.read(CHUNK)
                while True:
                    nxt = src.read(CHUNK)
                    final = not nxt
                    ct = aead.encrypt(prefix + i.to_bytes(4, "big"), chunk, blob.encode() + b"|" + i.to_bytes(8, "big") + (b"\1" if final else b"\0"))
                    out.write((len(ct) | (FINAL if final else 0)).to_bytes(4, "big") + ct)
                    size += len(chunk)
                    if final:
                        break
                    chunk, i = nxt, i + 1
                out.flush()
                os.fsync(out.fileno())
            os.replace(tmp, path)
        except BaseException:
            for p in (tmp, path):
                try:
                    os.unlink(p)
                except OSError:
                    pass
            raise
        return blob, size

    def _decrypt_blob(self, blob: str):
        """Yield the plaintext of a blob chunk by chunk. Raises VaultError if anything is missing or was tampered with."""
        aead = AESGCM(_hkdf(self._master, b"nova-vault/file/" + blob.encode()))
        try:
            f = open(self._blob_path(blob), "rb")
        except OSError:
            raise VaultError("An encrypted file is missing from the vault folder")
        with f:
            head = f.read(12)
            if len(head) != 12 or head[:4] != b"NVB1":
                raise VaultError("An encrypted file is damaged")
            prefix, i = head[4:], 0
            while True:
                raw = f.read(4)
                if len(raw) != 4:
                    raise VaultError("An encrypted file is incomplete")
                field = int.from_bytes(raw, "big")
                final, length = bool(field & FINAL), field & ~FINAL
                if length > CHUNK + 16:
                    raise VaultError("An encrypted file is damaged")
                ct = f.read(length)
                if len(ct) != length:
                    raise VaultError("An encrypted file is incomplete")
                try:
                    yield aead.decrypt(prefix + i.to_bytes(4, "big"), ct, blob.encode() + b"|" + i.to_bytes(8, "big") + (b"\1" if final else b"\0"))
                except InvalidTag:
                    raise VaultError("An encrypted file failed its integrity check (damaged or tampered with)")
                if final:
                    if f.read(1):
                        raise VaultError("An encrypted file is damaged")
                    return
                i += 1

    # ------------------------------------------------------------ browsing
    def list(self, rel: str = "", hidden: bool = False) -> dict:
        with self._lock:
            self._require()
            nid = self._walk(rel)
            if not self._nodes[nid]["d"]:
                raise VaultError("That folder no longer exists")
            items = []
            for name, cid in self._kids.get(nid, {}).items():
                n = self._nodes[cid]
                if not hidden and name.startswith("."):
                    continue
                items.append({"name": name, "dir": n["d"], "size": 0 if n["d"] else n["s"], "mtime": n["m"], "kind": "folder" if n["d"] else kind_of(name)})
            items.sort(key=lambda i: (not i["dir"], i["name"].lower()))
            truncated = len(items) > MAX_ENTRIES
            here = self._rel(nid)
            return {"path": here, "parent": None if not here else os.path.dirname(here), "items": items[:MAX_ENTRIES], "truncated": truncated,
                    "total": len(items)}

    def _file(self, rel: str) -> tuple:
        nid = self._walk(rel)
        n = self._nodes[nid]
        if n["d"]:
            raise VaultError("That is a folder")
        return nid, n

    def preview(self, rel: str) -> dict:
        with self._lock:
            self._require()
            _, n = self._file(rel)
            name, size = n["n"], n["s"]
            kind = kind_of(name)
            base = {"name": name, "size": size, "mtime": n["m"]}
            if kind == "image":
                if size > MAX_IMAGE:
                    return {**base, "kind": "none", "reason": "Too large to preview - use Open"}
                data = b"".join(self._decrypt_blob(n["b"]))
                return {**base, "kind": "image", "dataUrl": f"data:{IMAGE_TYPES[os.path.splitext(name)[1].lower()]};base64,{_b64(data)}"}
            if kind == "text":
                buf = bytearray()
                for part in self._decrypt_blob(n["b"]):
                    buf += part
                    if len(buf) > MAX_TEXT:
                        break
                if b"\0" in buf[:4096]:
                    return {**base, "kind": "none", "reason": "Not a text file - use Open"}
                return {**base, "kind": "text", "text": bytes(buf[:MAX_TEXT]).decode("utf-8", "replace"), "truncated": size > MAX_TEXT}
            return {**base, "kind": "none", "reason": "No preview for this type - use Open to view it in another app"}

    # ------------------------------------------------------------ changing things
    def mkdir(self, rel: str, name: str) -> dict:
        with self._lock:
            self._require()
            parent = self._walk(rel)
            if not self._nodes[parent]["d"]:
                raise VaultError("That folder no longer exists")
            name = valid_name(name)
            if name in self._kids.get(parent, {}):
                raise VaultError("Something with that name already exists")
            self._add(parent, name, is_dir=True)
            self._save_index()
            return self.list(rel)

    def rename(self, rel: str, new_name: str) -> dict:
        with self._lock:
            self._require()
            nid = self._walk(rel)
            if nid == ROOT:
                raise VaultError("The vault root can't be renamed")
            n, name = self._nodes[nid], valid_name(new_name)
            if name != n["n"] and name in self._kids.get(n["p"], {}):
                raise VaultError("Something with that name already exists")
            self._kids[n["p"]].pop(n["n"], None)
            n["n"] = name
            self._kids[n["p"]][name] = nid
            self._save_index()
            return self.list(self._rel(n["p"]))

    def delete(self, rel: str) -> dict:
        """Permanently remove a file or folder (and everything inside it)."""
        with self._lock:
            self._require()
            nid = self._walk(rel)
            if nid == ROOT:
                raise VaultError("The vault root can't be deleted")
            parent = self._nodes[nid]["p"]
            doomed, stack = [], [nid]
            while stack:
                cur = stack.pop()
                doomed.append(cur)
                stack.extend(self._kids.get(cur, {}).values())
            blobs = []
            self._kids[parent].pop(self._nodes[nid]["n"], None)
            for cur in doomed:
                n = self._nodes.pop(cur)
                self._kids.pop(cur, None)
                if n["b"]:
                    blobs.append(n["b"])
                self._opened.pop(cur, None)
            self._save_index()          # index first: a crash now leaves harmless orphan blobs, never dangling entries
            self._unlink_blobs(blobs)
            return self.list(self._rel(parent))

    # ------------------------------------------------------------ import / export / open
    def _inside_vault(self, real: str) -> bool:
        me = os.path.realpath(self.folder)
        return real == me or real.startswith(me + os.sep)

    def import_files(self, rel: str, sources, remove_originals: bool = False) -> dict:
        """Encrypt files / folders from the normal filesystem into the vault folder `rel`. Name clashes get "(2)" - never overwrite."""
        with self._lock:
            self._require()
            dest = self._walk(rel)
            if not self._nodes[dest]["d"]:
                raise VaultError("That folder no longer exists")
            if not isinstance(sources, list) or not sources or not all(isinstance(s, str) for s in sources):
                raise VaultError("Choose something to add")
            res = {"added": 0, "skipped": 0, "errors": []}
            try:
                for src in sources:
                    self._import_path(os.path.realpath(os.path.expanduser(src)), dest, res, remove_originals, top=True)
            finally:
                if res["added"]:
                    self._save_index()
            return {**res, **self.list(rel)}

    def _fail(self, res: dict, path: str, why: str) -> None:
        res["skipped"] += 1
        if len(res["errors"]) < MAX_ERRORS:
            res["errors"].append(f"{os.path.basename(path)}: {why}")

    def _import_path(self, real: str, parent: str, res: dict, remove: bool, top: bool = False) -> None:
        if self._inside_vault(real):
            return self._fail(res, real, "that is the vault's own folder")
        try:
            st = os.stat(real)
        except OSError as e:
            return self._fail(res, real, e.strerror or "can't read")
        name = os.path.basename(real.rstrip("/")) or "folder"
        if stat_mod.S_ISDIR(st.st_mode):
            try:
                valid_name(name)
            except VaultError:
                return self._fail(res, real, "invalid name")
            nid = self._kids.get(parent, {}).get(name) if not top else None
            if nid is None or not self._nodes[nid]["d"]:
                nid = self._add(parent, self._unique(parent, name), is_dir=True, mtime=st.st_mtime)
            try:
                entries = sorted(os.scandir(real), key=lambda e: e.name.lower())
            except OSError as e:
                return self._fail(res, real, e.strerror or "can't read")
            for e in entries:
                if e.is_symlink():
                    self._fail(res, e.path, "shortcuts (symlinks) are not followed")
                    continue
                self._import_path(e.path, nid, res, remove)
            return
        if not stat_mod.S_ISREG(st.st_mode):
            return self._fail(res, real, "not a regular file")
        try:
            valid_name(name)
            with open(real, "rb") as src:
                blob, size = self._encrypt_to_blob(src)
        except VaultError:
            return self._fail(res, real, "invalid name")
        except OSError as e:
            return self._fail(res, real, e.strerror or "can't read")
        self._add(parent, self._unique(parent, name), is_dir=False, size=size, blob=blob, mtime=st.st_mtime)
        res["added"] += 1
        if remove:
            try:
                os.unlink(real)
            except OSError:
                pass

    def export(self, paths, dest_folder: str) -> dict:
        """Decrypt files / folders out of the vault into a normal folder. Never overwrites: clashes get "(2)"."""
        with self._lock:
            self._require()
            dest = os.path.realpath(os.path.expanduser(dest_folder or ""))
            if not os.path.isdir(dest):
                raise VaultError("Choose a folder to export into")
            if self._inside_vault(dest):
                raise VaultError("Export to a folder outside the vault's own storage")
            if not isinstance(paths, list) or not paths or not all(isinstance(p, str) for p in paths):
                raise VaultError("Choose something to export")
            res = {"exported": 0, "errors": [], "folder": dest}
            for rel in paths:
                self._export_node(self._walk(rel), dest, res)
            return res

    @staticmethod
    def _free_name(folder: str, name: str) -> str:
        if not os.path.lexists(os.path.join(folder, name)):
            return name
        stem, ext = os.path.splitext(name)
        i = 2
        while os.path.lexists(os.path.join(folder, f"{stem} ({i}){ext}")):
            i += 1
        return f"{stem} ({i}){ext}"

    def _export_node(self, nid: str, folder: str, res: dict) -> None:
        n = self._nodes[nid]
        name = self._free_name(folder, n["n"] or "vault")
        target = os.path.join(folder, name)
        if n["d"]:
            os.mkdir(target, 0o700)
            for cid in list(self._kids.get(nid, {}).values()):
                self._export_node(cid, target, res)
            return
        try:
            self._extract(n, target)
            res["exported"] += 1
        except (OSError, VaultError) as e:
            if len(res["errors"]) < MAX_ERRORS:
                res["errors"].append(f"{n['n']}: {getattr(e, 'strerror', None) or e}")

    def _extract(self, n: dict, target: str) -> None:
        fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        ok = False
        try:
            with os.fdopen(fd, "wb") as out:
                for part in self._decrypt_blob(n["b"]):
                    out.write(part)
            os.utime(target, (n["m"], n["m"]))
            ok = True
        finally:
            if not ok:
                try:
                    os.unlink(target)
                except OSError:
                    pass

    def _temp_root(self) -> str:
        base = self._runtime or os.environ.get("XDG_RUNTIME_DIR") or tempfile.gettempdir()
        root = os.path.join(base, f"nova-vault-{self._id[:8]}")
        os.makedirs(root, mode=0o700, exist_ok=True)
        os.chmod(root, 0o700)
        return root

    def open(self, rel: str) -> None:
        """Decrypt one file to a private temporary folder (RAM-backed when available) and open it in the default app.
        If you save changes there they are encrypted back into the vault when it locks; the copy is then deleted."""
        with self._lock:
            self._require()
            nid, n = self._file(rel)
            folder = os.path.join(self._temp_root(), secrets.token_hex(6))
            os.makedirs(folder, mode=0o700)
            target = os.path.join(folder, n["n"])
            self._extract(n, target)
            self._opened[nid] = (target, os.stat(target).st_mtime_ns)
            self._spawn(["xdg-open", target])

    def _flush_opened(self) -> None:
        """Save edits made in other apps back into the vault, then remove every temporary decrypted copy."""
        saved = False
        for nid, (path, mtime) in list(self._opened.items()):
            try:
                if nid in self._nodes and os.stat(path).st_mtime_ns != mtime:
                    with open(path, "rb") as src:
                        blob, size = self._encrypt_to_blob(src)
                    old = self._nodes[nid]["b"]
                    self._nodes[nid].update(b=blob, s=size, m=int(time.time()))
                    self._save_index()
                    self._unlink_blobs([old])
                    saved = True
            except OSError:
                self._notice = "A file edited outside NOVA could not be saved back into the vault."
        self._opened = {}
        if saved:
            self._notice = "Changes made to opened files were saved back into the vault."
        if self._id:
            shutil.rmtree(os.path.join(self._runtime or os.environ.get("XDG_RUNTIME_DIR") or tempfile.gettempdir(), f"nova-vault-{self._id[:8]}"), ignore_errors=True)
