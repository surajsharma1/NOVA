"""Browse, preview and open files inside the unlocked vault. Every path from the UI is relative to the mount and is
resolved with realpath, so '..' and symlinks can never reach outside it. Nothing here deletes or overwrites a file."""
import base64
import mimetypes
import os
import shutil
import stat as stat_mod
from pathlib import Path

from core.vault import Vault, VaultError

MAX_ENTRIES = 3000
MAX_TEXT = 256 * 1024
MAX_IMAGE = 8 * 1024 * 1024
IMAGE_TYPES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".gif": "image/gif",
               ".webp": "image/webp", ".bmp": "image/bmp"}
TEXT_EXT = {".txt", ".md", ".json", ".csv", ".log", ".yaml", ".yml", ".toml", ".ini", ".conf", ".py", ".js", ".ts", ".tsx",
            ".html", ".css", ".xml", ".sh", ".c", ".h", ".cpp", ".rs", ".go", ".java", ".sql", ".env", ".cfg", ".rst", ".tex"}
BAD_NAME = ("/", "\0")
MAX_ERRORS = 20


def valid_name(name) -> str:
    if not isinstance(name, str) or not name.strip() or name in (".", "..") or any(c in name for c in BAD_NAME) or len(name) > 200:
        raise VaultError("That name isn't valid")
    return name.strip()


def free_name(folder: str, name: str) -> str:
    """`name`, or "name (2).ext" etc. if something with that name is already there. Nothing is ever overwritten."""
    if not os.path.lexists(os.path.join(folder, name)):
        return name
    stem, ext = os.path.splitext(name)
    i = 2
    while os.path.lexists(os.path.join(folder, f"{stem} ({i}){ext}")):
        i += 1
    return f"{stem} ({i}){ext}"


def kind_of(name: str) -> str:
    ext = os.path.splitext(name)[1].lower()
    return "image" if ext in IMAGE_TYPES else "text" if ext in TEXT_EXT else "other"


class VaultFiles:
    def __init__(self, vault: Vault, spawn=None):
        self._vault = vault
        self._spawn = spawn or vault._spawn

    def _root(self) -> str:
        if not self._vault._ismount(self._vault.mount):
            raise VaultError("The vault is locked")
        return os.path.realpath(self._vault.mount)

    def _resolve(self, rel) -> tuple:
        root = self._root()
        if not isinstance(rel, str) or "\0" in rel or len(rel) > 4096:
            raise VaultError("That path isn't valid")
        real = os.path.realpath(os.path.join(root, rel.lstrip("/")))
        if real != root and not real.startswith(root + os.sep):
            raise VaultError("That path is outside the vault")
        return root, real

    _name = staticmethod(valid_name)

    def _rel(self, root: str, real: str) -> str:
        return "" if real == root else os.path.relpath(real, root)

    def list(self, rel: str = "", hidden: bool = False) -> dict:
        root, real = self._resolve(rel)
        if not os.path.isdir(real):
            raise VaultError("That folder no longer exists")
        items = []
        try:
            with os.scandir(real) as it:
                for e in it:
                    if not hidden and e.name.startswith("."):
                        continue
                    try:
                        st = e.stat()
                        is_dir = stat_mod.S_ISDIR(st.st_mode)
                    except OSError:
                        continue
                    items.append({"name": e.name, "dir": is_dir, "size": 0 if is_dir else st.st_size, "mtime": int(st.st_mtime),
                                  "kind": "folder" if is_dir else kind_of(e.name)})
                    if len(items) >= MAX_ENTRIES:
                        break
        except PermissionError:
            raise VaultError("You don't have permission to open that folder")
        items.sort(key=lambda i: (not i["dir"], i["name"].lower()))
        here = self._rel(root, real)
        return {"path": here, "parent": None if not here else os.path.dirname(here), "items": items,
                "truncated": len(items) >= MAX_ENTRIES, "total": len(items)}

    def preview(self, rel: str) -> dict:
        root, real = self._resolve(rel)
        if not os.path.isfile(real):
            raise VaultError("That file no longer exists")
        size, name = os.path.getsize(real), os.path.basename(real)
        kind = kind_of(name)
        base = {"name": name, "size": size, "mtime": int(os.path.getmtime(real))}
        if kind == "image":
            if size > MAX_IMAGE:
                return {**base, "kind": "none", "reason": "Too large to preview - use Open"}
            data = Path(real).read_bytes()
            return {**base, "kind": "image", "dataUrl": f"data:{IMAGE_TYPES[os.path.splitext(name)[1].lower()]};base64,{base64.b64encode(data).decode()}"}
        if kind == "text":
            with open(real, "rb") as f:
                raw = f.read(MAX_TEXT + 1)
            if b"\0" in raw[:4096]:
                return {**base, "kind": "none", "reason": "Not a text file - use Open"}
            return {**base, "kind": "text", "text": raw[:MAX_TEXT].decode("utf-8", "replace"), "truncated": len(raw) > MAX_TEXT}
        return {**base, "kind": "none", "reason": "No preview for this type - use Open to view it in another app"}

    def open(self, rel: str) -> None:
        """Hand a file or folder to the desktop's default application (xdg-open)."""
        _, real = self._resolve(rel)
        if not os.path.exists(real):
            raise VaultError("That no longer exists")
        self._spawn(["xdg-open", real])

    def mkdir(self, rel: str, name: str) -> dict:
        _, parent = self._resolve(rel)
        target = os.path.join(parent, self._name(name))
        try:
            os.mkdir(target)
        except FileExistsError:
            raise VaultError("Something with that name already exists")
        except OSError as e:
            raise VaultError(f"Could not create the folder: {e.strerror}")
        return self.list(rel)

    def rename(self, rel: str, new_name: str) -> dict:
        root, src = self._resolve(rel)
        if src == root:
            raise VaultError("The vault root can't be renamed")
        dst = os.path.join(os.path.dirname(src), self._name(new_name))
        if os.path.lexists(dst):
            raise VaultError("Something with that name already exists")   # never overwrite
        try:
            os.rename(src, dst)
        except OSError as e:
            raise VaultError(f"Could not rename: {e.strerror}")
        return self.list(self._rel(root, os.path.dirname(src)))

    def delete(self, rel: str) -> dict:
        """Permanently remove a file or folder inside the vault. Only the parent folder is resolved, so a symlink is
        removed itself and never followed."""
        if not isinstance(rel, str) or not rel.strip("/"):
            raise VaultError("The vault root can't be deleted")
        parent_rel, name = os.path.split(rel.rstrip("/"))
        root, parent = self._resolve(parent_rel)
        target = os.path.join(parent, valid_name(name))
        if not os.path.lexists(target):
            raise VaultError("That no longer exists")
        try:
            if os.path.isdir(target) and not os.path.islink(target):
                shutil.rmtree(target)
            else:
                os.unlink(target)
        except OSError as e:
            raise VaultError(f"Could not delete: {e.strerror}")
        return self.list(self._rel(root, parent))

    def import_files(self, rel: str, sources, remove_originals: bool = False) -> dict:
        """Copy files / folders from outside into the vault folder `rel` (never overwrites; clashes get "(2)")."""
        root, dest = self._resolve(rel)
        if not os.path.isdir(dest):
            raise VaultError("That folder no longer exists")
        if not isinstance(sources, list) or not sources or not all(isinstance(s, str) for s in sources):
            raise VaultError("Choose something to add")
        res = {"added": 0, "skipped": 0, "errors": []}
        for src in sources:
            real = os.path.realpath(os.path.expanduser(src))
            if real == root or real.startswith(root + os.sep):
                self._skip(res, real, "it is already inside the vault")
                continue
            self._copy_in(real, dest, res, remove_originals)
        return {**res, **self.list(rel)}

    @staticmethod
    def _skip(res: dict, path: str, why: str) -> None:
        res["skipped"] += 1
        if len(res["errors"]) < MAX_ERRORS:
            res["errors"].append(f"{os.path.basename(path)}: {why}")

    def _copy_in(self, real: str, folder: str, res: dict, remove: bool) -> None:
        name = os.path.basename(real.rstrip("/")) or "folder"
        try:
            if os.path.isdir(real):
                target = os.path.join(folder, free_name(folder, name))
                os.mkdir(target, 0o700)
                for e in sorted(os.scandir(real), key=lambda e: e.name.lower()):
                    if e.is_symlink():
                        self._skip(res, e.path, "shortcuts (symlinks) are not followed")
                    else:
                        self._copy_in(e.path, target, res, remove)
            elif os.path.isfile(real):
                shutil.copy2(real, os.path.join(folder, free_name(folder, name)))
                res["added"] += 1
                if remove:
                    os.unlink(real)
            else:
                self._skip(res, real, "not a regular file")
        except OSError as e:
            self._skip(res, real, e.strerror or "can't copy")

    def export(self, paths, dest_folder: str) -> dict:
        """Copy files / folders out of the vault into a normal folder (never overwrites)."""
        root = self._root()
        dest = os.path.realpath(os.path.expanduser(dest_folder or ""))
        if not os.path.isdir(dest):
            raise VaultError("Choose a folder to export into")
        if dest == root or dest.startswith(root + os.sep):
            raise VaultError("Choose a folder outside the vault")
        if not isinstance(paths, list) or not paths or not all(isinstance(p, str) for p in paths):
            raise VaultError("Choose something to export")
        res = {"added": 0, "skipped": 0, "errors": []}
        for rel in paths:
            self._copy_in(self._resolve(rel)[1], dest, res, False)
        return {"exported": res["added"], "errors": res["errors"], "folder": dest}
