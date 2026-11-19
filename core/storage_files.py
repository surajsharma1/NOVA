"""Browsing and deleting your own files from the Storage page: the biggest files, a folder-by-folder size browser, and
deletion to the Trash (recoverable) or permanently.

Everything runs as you and stays inside your home folder and your other data drives. Symlinks are never followed, the roots
themselves, your keys/passwords and NOVA's own data can never be deleted, and no path is ever put into a shell."""
import heapq
import os
import shutil
import subprocess
import time
from pathlib import Path

from core.storage import mounted_drives, size_of

PROTECTED_IN_HOME = (".ssh", ".gnupg", ".local/share/keyrings", ".local/share/kwalletd", ".local/share/nova")
SKIPPED_DIRS = {".snapshots", "Trash", ".Trash"}   # never searched for big files: Btrfs snapshots and trash (empty it from Cleanup)
MAX_ENTRIES, MAX_DELETE = 200, 200
MEASURE_TIMEOUT_S = 90


class FileAccessError(ValueError):
    """Message is safe to show to the user."""


def _inside(path: Path, base: Path) -> bool:
    return path == base or base in path.parents


class FileAccess:
    def __init__(self, home=None, mounts=None, run=subprocess.run):
        self.home = Path(os.path.realpath(home or Path.home()))
        self._mounts, self._run = mounts, run

    def roots(self) -> list:
        """Where you can look: your home folder, then every other mounted data drive (not the system, not /boot)."""
        drives = self._mounts if self._mounts is not None else mounted_drives()
        extra = [m for m in drives if m != "/" and not m.startswith("/boot") and not _inside(Path(m), self.home)]
        return [str(self.home), *extra]

    def resolve(self, path) -> Path:
        """The path, made absolute with its folder resolved but the last name left alone (so a symlink is never followed).
        Raises FileAccessError unless it lies inside one of the roots."""
        if not isinstance(path, str) or not path or "\0" in path:
            raise FileAccessError("That path isn't valid")
        raw = Path(os.path.abspath(os.path.expanduser(path)))
        real = raw if raw.parent == raw else Path(os.path.realpath(raw.parent)) / raw.name
        if not any(_inside(real, Path(os.path.realpath(r))) for r in self.roots()):
            raise FileAccessError("Only your home folder and your data drives can be used here")
        return real

    def is_protected(self, path: Path) -> bool:
        """Roots, drives mounted anywhere (a delete must never reach into another drive), and the protected places in home,
        including every folder that contains one of them (deleting ~/.local/share would remove the keyring inside it)."""
        if any(path == Path(os.path.realpath(r)) for r in self.roots()) or os.path.ismount(path):
            return True
        drives = self._mounts if self._mounts is not None else mounted_drives()
        if any(m != "/" and _inside(Path(m), path) for m in drives):
            return True
        return any(_inside(path, self.home / p) or _inside(self.home / p, path) for p in PROTECTED_IN_HOME)

    # ---- folder browser
    def browse(self, path=None) -> dict:
        """One folder level with the size of everything in it, biggest first (stays on the same drive)."""
        cur = self.resolve(path or str(self.home))
        if cur.is_symlink() or not cur.is_dir():
            raise FileAccessError("That isn't a folder")
        try:
            r = self._run(["du", "-0", "-x", "-a", "-B1", "--max-depth=1", "--", str(cur)], capture_output=True, timeout=MEASURE_TIMEOUT_S)
        except subprocess.TimeoutExpired:
            raise FileAccessError("This folder is too big to measure in time. Open a smaller folder inside it.")
        except OSError:
            raise FileAccessError("Could not measure this folder (the 'du' program is missing)")
        total, entries = 0, []
        for rec in r.stdout.split(b"\0"):
            size, _, name = rec.decode("utf-8", "surrogateescape").partition("\t")
            if not name or not size.isdigit():
                continue
            if name == str(cur):
                total = int(size)
            else:
                entries.append({"name": os.path.basename(name), "path": name, "size": int(size),
                                "isDir": os.path.isdir(name) and not os.path.islink(name)})
        entries.sort(key=lambda e: e["size"], reverse=True)
        parent = None if any(cur == Path(os.path.realpath(x)) for x in self.roots()) else str(cur.parent)
        return {"path": str(cur), "parent": parent, "total": total, "entries": entries[:MAX_ENTRIES], "more": max(len(entries) - MAX_ENTRIES, 0)}

    # ---- biggest files
    def largest(self, path=None, min_mb=100, limit=40, budget_s=25.0, now=time.monotonic) -> dict:
        """The biggest regular files under `path` at least `min_mb` MB large. Gives up searching after `budget_s` seconds
        and says so (`complete` False) instead of hanging."""
        root = self.resolve(path or str(self.home))
        if root.is_symlink() or not root.is_dir():
            raise FileAccessError("That isn't a folder")
        floor, start, best, dev, complete = max(int(min_mb), 0) * 1024 * 1024, now(), [], os.lstat(root).st_dev, True
        for folder, dirs, files in os.walk(root, followlinks=False):
            if now() - start > budget_s:
                complete = False
                break
            dirs[:] = [d for d in dirs if d not in SKIPPED_DIRS and not os.path.islink(os.path.join(folder, d))
                       and os.lstat(os.path.join(folder, d)).st_dev == dev]
            for name in files:
                full = os.path.join(folder, name)
                try:
                    st = os.lstat(full)
                except OSError:
                    continue
                if st.st_size >= floor and os.path.isfile(full) and not os.path.islink(full):
                    heapq.heappush(best, (st.st_size, full))
                    if len(best) > limit:
                        heapq.heappop(best)
        return {"path": str(root), "complete": complete,
                "files": [{"size": s, "path": p} for s, p in sorted(best, reverse=True)]}

    # ---- deleting
    def delete(self, paths, mode: str) -> dict:
        """Move to the Trash ("trash") or remove for good ("permanent"). Returns {done, failed, freed}; one failure never stops the rest."""
        if mode not in ("trash", "permanent"):
            raise FileAccessError("Choose Trash or permanent delete")
        if not isinstance(paths, list) or not paths or len(paths) > MAX_DELETE or not all(isinstance(p, str) for p in paths):
            raise FileAccessError(f"Choose between 1 and {MAX_DELETE} items")
        if mode == "trash" and shutil.which("gio") is None:
            raise FileAccessError("Moving to the Trash needs the 'gio' program. Use permanent delete instead.")
        done, failed, freed = [], [], 0
        for raw in dict.fromkeys(paths):
            try:
                target = self.resolve(raw)
                if self.is_protected(target):
                    raise FileAccessError("Protected: keys, passwords, NOVA's data, drives and the folders that hold them are never deleted")
                if not os.path.lexists(target):
                    raise FileAccessError("It no longer exists")
                size = size_of(target)
                self._remove(target, mode)
            except (FileAccessError, OSError, subprocess.SubprocessError) as e:
                failed.append({"path": raw, "reason": str(e) if isinstance(e, FileAccessError) else (getattr(e, "strerror", None) or "Could not delete it")})
                continue
            done.append(raw)
            freed += size
        return {"done": done, "failed": failed, "freed": freed if mode == "permanent" else 0}

    def _remove(self, target: Path, mode: str) -> None:
        if mode == "trash":
            r = self._run(["gio", "trash", "--", str(target)], capture_output=True, text=True, timeout=120)
            if r.returncode != 0:
                raise FileAccessError("The Trash refused it: " + (r.stderr.strip().splitlines() or ["unknown error"])[-1])
        elif target.is_dir() and not target.is_symlink():
            shutil.rmtree(target)
        else:
            target.unlink()
