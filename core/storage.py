"""Storage Guardian, user-level part: everything here runs as YOU and only touches
your own caches/trash. Root-only cleanups live in helper/nova-helper.
Safety: symlinks are never followed, nothing outside the listed locations is touched."""
import os
import shutil
import subprocess
import time
from pathlib import Path

WARN, HIGH, CRITICAL = 70, 80, 90
TMP_AGE_S = 7 * 86400
REAL_FILESYSTEMS = {"ext2", "ext3", "ext4", "btrfs", "xfs", "f2fs", "jfs", "zfs", "vfat", "exfat", "ntfs", "ntfs3", "fuseblk"}
USER_ACTIONS = {
    "trash": ("Trash (all drives)", "Empties your trash folders. Trash is real disk space."),
    "user_cache": ("User cache (~/.cache)", "Apps rebuild this automatically; the next launch may be slower."),
    "dev_cache": ("Developer caches (npm, pnpm)", "Downloaded packages; fetched again on the next install."),
    "tmp_old": ("Old temp files", "Your files in /tmp older than 7 days."),
    "flatpak": ("Unused Flatpak runtimes", "Flatpak runtimes nothing uses any more."),
}


def _is_real_dir(path: Path) -> bool:
    """A plain folder (not a symlink) that we are allowed to look at; anything unreadable (e.g. root-owned) counts as absent."""
    try:
        return path.is_dir() and not path.is_symlink()
    except OSError:
        return False


def mounted_drives(mounts_file="/proc/mounts") -> list:
    """Mount points of the real drives, one per filesystem (Btrfs subvolumes such as / and /home share one pool), "/" first."""
    chosen = {}
    try:
        lines = Path(mounts_file).read_text().splitlines()
    except OSError:
        return ["/"]
    for line in lines:
        parts = line.split()
        if len(parts) < 3 or not parts[0].startswith("/dev/") or parts[2] not in REAL_FILESYSTEMS:
            continue
        mount = parts[1].replace("\\040", " ")
        if parts[0] not in chosen or len(mount) < len(chosen[parts[0]]):
            chosen[parts[0]] = mount
    return sorted(set(chosen.values()), key=lambda m: (m != "/", m))


def human(n: float) -> str:
    for unit in ("B", "KiB", "MiB", "GiB", "TiB"):
        if abs(n) < 1024 or unit == "TiB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024
    return "0 B"


def size_of(path) -> int:
    """Disk usage without following symlinks or crossing filesystems."""
    try:
        st = os.lstat(path)
    except OSError:
        return 0
    total = st.st_blocks * 512
    if os.path.isdir(path) and not os.path.islink(path):
        try:
            with os.scandir(path) as it:
                for e in it:
                    if e.is_dir(follow_symlinks=False):
                        if e.stat(follow_symlinks=False).st_dev == st.st_dev:
                            total += size_of(e.path)
                    else:
                        total += e.stat(follow_symlinks=False).st_blocks * 512
        except OSError:
            pass
    return total


def purge_children(path, dry=False, keep=()) -> int:
    """Remove everything inside `path` (not `path` itself) except names in `keep`; returns bytes."""
    freed = 0
    if os.path.islink(path) or not os.path.isdir(path):
        return 0
    for name in os.listdir(path):
        if name in keep:
            continue
        p = os.path.join(path, name)
        size = size_of(p)
        if not dry:
            try:
                if os.path.isdir(p) and not os.path.islink(p):
                    os.chmod(p, 0o700)
                    shutil.rmtree(p, ignore_errors=True)
                else:
                    os.unlink(p)
            except OSError:
                continue
        freed += size
    return freed


def status(mounts=None) -> dict:
    def entry(mp):
        u = shutil.disk_usage(mp)
        pct = round(u.used / u.total * 100)
        level = "critical" if pct >= CRITICAL else "high" if pct >= HIGH else "warn" if pct >= WARN else "ok"
        return {"mount": mp, "total": u.total, "used": u.used, "free": u.free, "percent": pct, "level": level}
    return {"drives": [entry(m) for m in (mounts if mounts is not None else mounted_drives())]}


class UserCleaner:
    def __init__(self, home=None, uid=None, tmp="/tmp", mounts=None, run=subprocess.run, now=time.time):
        """`mounts`: drives whose trash is emptied too; None means every real drive that is mounted right now."""
        self.home, self.uid, self.tmp = Path(home or Path.home()), uid if uid is not None else os.getuid(), tmp
        self.mounts, self._run, self._now = mounts, run, now

    def trash_dirs(self) -> list:
        dirs = [self.home / ".local/share/Trash"]
        for m in (self.mounts if self.mounts is not None else mounted_drives()):
            if m != "/":
                dirs += [Path(m) / f".Trash-{self.uid}", Path(m) / ".Trash" / str(self.uid)]
        return [d for d in dirs if _is_real_dir(d)]

    def _old_tmp(self) -> list:
        out, cutoff = [], self._now() - TMP_AGE_S
        try:
            for e in os.scandir(self.tmp):
                try:
                    st = e.stat(follow_symlinks=False)
                except OSError:
                    continue
                if e.is_file(follow_symlinks=False) and st.st_uid == self.uid and st.st_mtime < cutoff:
                    out.append((e.path, st.st_blocks * 512))
        except OSError:
            pass
        return out

    def dev_cache_dirs(self) -> list:
        return [self.home / ".npm" / "_cacache", self.home / ".local/share/pnpm/store"]

    def sizes(self) -> dict:
        return {"trash": sum(size_of(d) for d in self.trash_dirs()), "user_cache": size_of(self.home / ".cache"),
                "dev_cache": sum(size_of(d) for d in self.dev_cache_dirs()),
                "tmp_old": sum(s for _, s in self._old_tmp()),
                "flatpak": None if not shutil.which("flatpak") else 0}

    def clean(self, action: str, dry=False) -> dict:
        """Returns {status, freed, message}."""
        if action == "trash":
            freed = 0
            for t in self.trash_dirs():
                for sub in ("files", "info", "expunged"):
                    freed += purge_children(str(t / sub), dry)
                if not dry:
                    (t / "directorysizes").unlink(missing_ok=True)
            return {"status": "ok", "freed": freed, "message": "Trash emptied" if not dry else "Trash would be emptied"}
        if action == "user_cache":
            freed = purge_children(str(self.home / ".cache"), dry, keep=("nova",))
            return {"status": "ok", "freed": freed, "message": "Caches cleared" if not dry else "Caches would be cleared"}
        if action == "dev_cache":
            freed = sum(purge_children(str(d), dry) for d in self.dev_cache_dirs())
            return {"status": "ok", "freed": freed, "message": "Developer caches cleared" if not dry else "Developer caches would be cleared"}
        if action == "tmp_old":
            freed = 0
            for path, size in self._old_tmp():
                if not dry:
                    try:
                        os.unlink(path)
                    except OSError:
                        continue
                freed += size
            return {"status": "ok", "freed": freed, "message": "Old temp files removed" if not dry else "Would remove old temp files"}
        if action == "flatpak":
            if not shutil.which("flatpak"):
                return {"status": "skipped", "freed": 0, "message": "Flatpak is not installed"}
            if dry:
                return {"status": "ok", "freed": 0, "message": "Would remove unused runtimes"}
            r = self._run(["flatpak", "uninstall", "--user", "--unused", "-y"], capture_output=True, text=True, timeout=600)
            return {"status": "ok" if r.returncode == 0 else "failed", "freed": 0,
                    "message": "Unused runtimes removed" if r.returncode == 0 else "flatpak failed"}
        raise ValueError(f"Unknown action {action}")
