"""All of the person's private vaults. Each has its own name, kind and password:
    nova   NOVA's own encrypted vault (core/nova_vault.py): needs nothing installed.
    cryfs  an existing CryFS vault, mounted as the normal user (core/vault.py).
The list is remembered in NOVA's settings (names and folders only - never a password). Every operation takes a vault id."""
import json
import os
import re
import secrets
import shutil
from pathlib import Path

from core import system
from core.nova_vault import NovaVault
from core.vault import KEY_DIR, KEY_MOUNT, Vault, VaultError, default_search_roots, iter_vaults
from core.vault_files import VaultFiles

KEY = "vaults"
MAX_NAME = 60
MAX_VAULTS = 50


def _clean_name(name, default: str) -> str:
    n = re.sub(r"\s+", " ", name).strip() if isinstance(name, str) else ""
    if len(n) > MAX_NAME or "\0" in n:
        raise VaultError(f"Use a name of at most {MAX_NAME} characters")
    return n or default


class VaultRegistry:
    def __init__(self, settings, which=shutil.which, data_dir=None, spawn=system.spawn, search_roots=None, runtime_dir=None, kdf_n=None):
        self._settings, self._which, self._spawn = settings, which, spawn
        self._data = Path(data_dir) if data_dir else Path.home() / ".local" / "share" / "nova"
        self._roots = default_search_roots() if search_roots is None else list(search_roots)
        self._runtime, self._kdf_n = runtime_dir, kdf_n
        self._ctrl: dict = {}
        self._files: dict = {}
        self._init_done = False

    # ---------------------------------------------------------------- records
    def _load(self) -> list:
        try:
            recs = json.loads(self._settings.get(KEY) or "[]")
            return [r for r in recs if isinstance(r, dict) and r.get("id") and r.get("kind") in ("nova", "cryfs") and r.get("dir")]
        except ValueError:
            return []

    def _save(self, recs: list) -> None:
        self._settings.set(KEY, json.dumps(recs))

    def _rec(self, vid) -> dict:
        self._start()
        for r in self._load():
            if r["id"] == vid:
                return r
        raise VaultError("That vault doesn't exist any more")

    def _start(self) -> None:
        """First run only: adopt the single CryFS vault older NOVA versions remembered, or find existing ones."""
        if self._init_done:
            return
        self._init_done = True
        if self._settings.get(KEY):
            return
        recs: list = []
        legacy = self._settings.get(KEY_DIR)
        found = [legacy] if legacy and os.path.isfile(os.path.join(legacy, "cryfs.config")) else self._discover_dirs()
        for d in found:
            recs.append(self._new_cryfs_record(recs, "", d, self._settings.get(KEY_MOUNT) if len(recs) == 0 else ""))
        self._save(recs)

    # ---------------------------------------------------------------- controllers
    def _controller(self, rec: dict):
        c = self._ctrl.get(rec["id"])
        if c is None:
            if rec["kind"] == "nova":
                kw = {"runtime_dir": self._runtime} if self._runtime else {}
                c = NovaVault(rec["dir"], spawn=self._spawn, name=rec["name"], **kw)
            else:
                c = Vault(vault=rec["dir"], mount=rec["mount"], which=self._which, spawn=self._spawn, search_roots=[])
            self._ctrl[rec["id"]] = c
        return c

    def _with_status(self, rec: dict) -> dict:
        s = self._controller(rec).status()
        return {**s, "id": rec["id"], "name": rec["name"], "kind": rec["kind"]}

    def list(self) -> dict:
        self._start()
        return {"vaults": [self._with_status(r) for r in self._load()]}

    def status(self, vid) -> dict:
        return self._with_status(self._rec(vid))

    def unlock(self, vid, password) -> dict:
        rec = self._rec(vid)
        self._controller(rec).unlock(password)
        return self._with_status(rec)

    def lock(self, vid) -> dict:
        rec = self._rec(vid)
        self._controller(rec).lock()
        return self._with_status(rec)

    def busy_files(self, vid) -> list:
        return self._controller(self._rec(vid)).busy_files()

    def open_folder(self, vid) -> None:
        self._controller(self._rec(vid)).open_folder()

    def files(self, vid):
        """The file operations of an unlocked vault (list / preview / open / mkdir / rename / delete / import / export)."""
        rec = self._rec(vid)
        c = self._controller(rec)
        if rec["kind"] == "nova":
            return c
        if vid not in self._files:
            self._files[vid] = VaultFiles(c)
        return self._files[vid]

    def change_password(self, vid, current, new) -> dict:
        rec = self._rec(vid)
        if rec["kind"] != "nova":
            raise VaultError("CryFS vaults keep their password inside CryFS; change it with the cryfs tools")
        self._controller(rec).change_password(current, new)
        return self._with_status(rec)

    # ---------------------------------------------------------------- adding / removing
    def _unique_id(self, recs: list) -> str:
        while True:
            vid = secrets.token_hex(4)
            if all(r["id"] != vid for r in recs):
                return vid

    def _default_mount(self, recs: list) -> str:
        taken = {r.get("mount") for r in recs}
        home = Path.home()
        for cand in [home / "Private"] + [home / f"Private {i}" for i in range(2, 100)]:
            if str(cand) not in taken:
                return str(cand)
        raise VaultError("Too many vaults")

    def _new_cryfs_record(self, recs: list, name: str, folder: str, mount: str = "") -> dict:
        folder = os.path.abspath(os.path.expanduser(folder))
        mount = os.path.abspath(os.path.expanduser(mount)) if mount else self._default_mount(recs)
        default = Path(folder).parent.name if Path(folder).name.startswith(".") else Path(folder).name
        return {"id": self._unique_id(recs), "name": _clean_name(name, default.strip(". ").title() or "Vault"), "kind": "cryfs", "dir": folder, "mount": mount}

    def _check_room(self, recs: list) -> None:
        if len(recs) >= MAX_VAULTS:
            raise VaultError("That is the most vaults NOVA can manage")

    def create_nova(self, name, folder, password) -> dict:
        """Create a brand-new encrypted NOVA vault. `folder` empty -> a folder inside NOVA's own data directory."""
        self._start()
        recs = self._load()
        self._check_room(recs)
        vid = self._unique_id(recs)
        path = os.path.abspath(os.path.expanduser(folder)) if isinstance(folder, str) and folder.strip() else str(self._data / "vaults" / vid)
        if any(r["dir"] == path for r in recs):
            raise VaultError("Another vault already uses that folder")
        kw = {"kdf_n": self._kdf_n} if self._kdf_n else {}
        NovaVault.create(path, password, **kw)
        rec = {"id": vid, "name": _clean_name(name, "Private vault"), "kind": "nova", "dir": path}
        self._save(recs + [rec])
        return self._with_status(rec)

    def add_cryfs(self, name, folder, mount="") -> dict:
        self._start()
        recs = self._load()
        self._check_room(recs)
        if not isinstance(folder, str) or not folder.strip():
            raise VaultError("Choose the CryFS vault folder")
        path = os.path.abspath(os.path.expanduser(folder))
        if not os.path.isfile(os.path.join(path, "cryfs.config")):
            raise VaultError("That folder isn't a CryFS vault (no cryfs.config in it)")
        rec = self._new_cryfs_record(recs, name, path, mount if isinstance(mount, str) else "")
        self._check_cryfs_paths(recs, rec)
        self._save(recs + [rec])
        return self._with_status(rec)

    @staticmethod
    def _check_cryfs_paths(others: list, rec: dict) -> None:
        a, b = rec["dir"], rec["mount"]
        if a == b or a.startswith(b + os.sep) or b.startswith(a + os.sep):
            raise VaultError("The encrypted folder and the mount folder must be separate folders, not inside each other")
        for r in others:
            if r["id"] != rec["id"] and (r["dir"] == a or r.get("mount") == b):
                raise VaultError("Another vault already uses that folder")

    def discover(self) -> dict:
        """Existing CryFS vaults on this computer that aren't in the list yet."""
        self._start()
        known = {r["dir"] for r in self._load()}
        return {"found": [{"folder": d, "name": _clean_name("", Path(d).parent.name if Path(d).name.startswith(".") else Path(d).name)}
                          for d in self._discover_dirs() if os.path.abspath(d) not in known]}

    def _discover_dirs(self) -> list:
        return list(iter_vaults(self._roots))[:20]

    def rename(self, vid, name) -> dict:
        recs = self._load_checked(vid)
        rec = next(r for r in recs if r["id"] == vid)
        rec["name"] = _clean_name(name, rec["name"])
        self._save(recs)
        c = self._ctrl.get(vid)
        if c is not None and rec["kind"] == "nova":
            c.name = rec["name"]
        return self._with_status(rec)

    def _load_checked(self, vid) -> list:
        self._rec(vid)
        return self._load()

    def remove(self, vid) -> dict:
        """Forget a vault. Its data is NOT touched or deleted; it can be added again later."""
        recs = self._load_checked(vid)
        if self._controller(next(r for r in recs if r["id"] == vid)).status()["mounted"]:
            raise VaultError("Lock the vault before removing it from the list")
        self._save([r for r in recs if r["id"] != vid])
        self._ctrl.pop(vid, None)
        self._files.pop(vid, None)
        return self.list()

    def set_location(self, vid, vault, mount) -> dict:
        recs = self._load_checked(vid)
        rec = next(r for r in recs if r["id"] == vid)
        if rec["kind"] != "cryfs":
            raise VaultError("Only CryFS vaults have a separate mount folder")
        try:
            c = self._controller(rec)
            c.set_location(vault, mount)
            updated = {**rec, "dir": c.vault, "mount": c.mount}
            self._check_cryfs_paths(recs, updated)
            self._save([updated if r["id"] == vid else r for r in recs])
        finally:
            self._ctrl.pop(vid, None)      # rebuilt from the saved record, so a rejected change leaves nothing half-applied
            self._files.pop(vid, None)
        return self._with_status(updated)

    def close(self) -> None:
        """NOVA is quitting: lock the built-in encrypted vaults (this saves edits made in other apps and deletes the temporary
        decrypted copies). CryFS mounts are left as they are, exactly as before."""
        for rec in self._load():
            c = self._ctrl.get(rec["id"])
            if rec["kind"] == "nova" and c is not None and c.status()["mounted"]:
                try:
                    c.lock()
                except VaultError:
                    pass
