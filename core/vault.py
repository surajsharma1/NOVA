"""Private vault (CryFS): mount/unmount as the normal user. Runs as YOU, not root: FUSE mounts
made by root would be invisible to you and root's $HOME is wrong.
The password goes only to cryfs's stdin - never argv, env, logs or disk."""
import errno
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
from pathlib import Path

from core import system

WRONG_PASSWORD = 11  # cryfs exit code
MAX_FAILS, LOCKOUT_S = 5, 60
MOUNT_WAIT_S = 60


KEY_DIR, KEY_MOUNT = "vault_dir", "vault_mount"   # settings keys: where the encrypted data and the decrypted mount live


class VaultError(ValueError):
    """Message is safe to show to the user."""


def install_hint() -> str:
    """Distro-specific install command for the 'CryFS is not installed' message (NOVA runs on Kubuntu and Tumbleweed)."""
    ids = ""
    try:
        ids = Path("/etc/os-release").read_text().lower()
    except OSError:
        pass
    if "suse" in ids:
        return "sudo zypper install cryfs"
    if "fedora" in ids:
        return "sudo dnf install cryfs"
    if "arch" in ids:
        return "sudo pacman -S cryfs"
    return "sudo apt install cryfs"


def open_files(mount: str, skip_pid: int | None = None) -> list:
    """Programs of yours that hold files, folders or their working directory inside `mount` (reads /proc, needs no lsof/fuser).
    Used to refuse locking instead of forcing the unmount."""
    root = os.path.realpath(mount)
    found = {}
    me = os.getpid() if skip_pid is None else skip_pid
    for pid in (d for d in os.listdir("/proc") if d.isdigit()):
        if int(pid) == me:
            continue
        base = f"/proc/{pid}"
        targets = []
        try:
            targets.append(os.readlink(f"{base}/cwd"))
            for fd in os.listdir(f"{base}/fd"):
                try:
                    targets.append(os.readlink(f"{base}/fd/{fd}"))
                except OSError:
                    pass
        except OSError:
            continue   # not ours / already gone
        if any(t == root or t.startswith(root + os.sep) for t in targets):
            try:
                name = Path(f"{base}/comm").read_text().strip()
            except OSError:
                name = "?"
            found[pid] = name
    return [{"pid": int(k), "name": v} for k, v in sorted(found.items(), key=lambda kv: int(kv[0]))]


SCAN_DEPTH, SCAN_RETRY_S = 3, 10
SKIP_DIRS = {"node_modules", ".git", ".cache", ".local", ".npm", ".cargo", ".rustup", "venv", ".venv", "__pycache__", "snap", ".var", "site-packages"}


def default_search_roots() -> list:
    home = Path.home()
    user = home.name
    return [str(home / "Documents"), str(home), "/mnt", f"/run/media/{user}", f"/media/{user}", "/media"]


def iter_vaults(roots, depth=SCAN_DEPTH, skip=()):
    """Yield every folder under roots (searched breadth-first, shallow before deep) that holds a CryFS vault (cryfs.config).
    Never follows symlinks and skips heavy folders and `skip` (e.g. a mount folder, which shows decrypted data)."""
    seen, level = set(), [r for r in roots if os.path.isdir(r)]
    skip = [os.path.abspath(x) for x in skip]
    for _ in range(depth + 1):
        nxt = []
        for d in level:
            real = os.path.realpath(d)
            if real in seen or any(real == k or real.startswith(k + os.sep) for k in skip):
                continue
            seen.add(real)
            if os.path.isfile(os.path.join(d, "cryfs.config")):
                yield d
                continue          # a vault's insides are encrypted blocks: never search into one
            try:
                with os.scandir(d) as it:
                    nxt += [e.path for e in it if e.name not in SKIP_DIRS and e.is_dir(follow_symlinks=False)]
            except OSError:
                continue
        level = nxt


def find_vault(roots, depth=SCAN_DEPTH, skip=()) -> str:
    """The first CryFS vault under roots, or ""."""
    return next(iter_vaults(roots, depth, skip), "")


class Vault:
    def __init__(self, vault=None, mount=None, run=subprocess.run, which=shutil.which,
                 ismount=os.path.ismount, clock=time.monotonic, spawn=system.spawn, sleep=time.sleep,
                 settings=None, files=open_files, search_roots=None):
        home = Path.home()
        self._settings, self._files = settings, files
        self._vault = str(vault or home / "Documents" / ".private")
        self._mount = str(mount or home / "Private")
        self._run, self._which, self._ismount, self._clock, self._spawn = run, which, ismount, clock, spawn
        self._sleep = sleep
        self._fails, self._locked_until = 0, 0.0
        self._op = ""                    # "unlocking" / "locking" while an operation runs
        self._op_lock = threading.Lock()
        self._error = ""                 # last failure, shown as state "error" until the next successful action
        self._was_mounted = False        # to notice an unmount that happened outside NOVA
        self._notice = ""
        self._search_roots = default_search_roots() if search_roots is None else list(search_roots)
        self._next_scan = 0.0            # throttle: status() is polled, a folder scan is not free

    # ---- where the vault lives (remembered in NOVA's settings, never hardcoded elsewhere)
    @property
    def vault(self) -> str:
        return (self._settings.get(KEY_DIR) if self._settings is not None else "") or self._vault

    @property
    def mount(self) -> str:
        return (self._settings.get(KEY_MOUNT) if self._settings is not None else "") or self._mount

    def location(self) -> dict:
        return {"vault": self.vault, "mount": self.mount}

    def set_location(self, vault, mount) -> dict:
        if self._op or self._ismount(self.mount):
            raise VaultError("Lock the vault before changing its location")
        paths = []
        for label, v in (("encrypted folder", vault), ("mount folder", mount)):
            if not isinstance(v, str) or not v.strip() or "\0" in v or len(v) > 4096:
                raise VaultError(f"Choose the {label}")
            p = os.path.abspath(os.path.expanduser(v.strip()))
            paths.append(p)
        a, b = paths
        if a == b or a.startswith(b + os.sep) or b.startswith(a + os.sep):
            raise VaultError("The encrypted folder and the mount folder must be separate folders, not inside each other")
        if self._settings is not None:
            self._settings.set(KEY_DIR, a)
            self._settings.set(KEY_MOUNT, b)
        else:
            self._vault, self._mount = a, b
        self._error = self._notice = ""
        return self.status()

    def _autolocate(self) -> None:
        """The configured folder holds no vault: look for one (e.g. it was moved, or the default guess was wrong) and
        remember it. Only ever adopts a folder that really contains cryfs.config, so nothing is ever created."""
        if os.path.isfile(os.path.join(self.vault, "cryfs.config")) or self._op or self._clock() < self._next_scan:
            return
        self._next_scan = self._clock() + SCAN_RETRY_S
        found = find_vault(self._search_roots, skip=[self.mount])
        if not found:
            return
        found = os.path.abspath(found)
        if self._settings is not None:
            self._settings.set(KEY_DIR, found)
        else:
            self._vault = found

    def status(self) -> dict:
        """state: locked | unlocking | unlocked | locking | error. Always derived from the real mount table, so a vault
        mounted before NOVA started (recovery) or unmounted behind its back is reported correctly."""
        wait = max(0, int(self._locked_until - self._clock()))
        self._autolocate()
        mounted = self._ismount(self.mount)
        if self._was_mounted and not mounted and not self._op:
            self._notice = "The vault was unmounted outside NOVA."
        self._was_mounted = mounted
        if mounted:
            self._notice = self._error = ""
        state = self._op or ("unlocked" if mounted else "error" if self._error else "locked")
        s = {"installed": bool(self._which("cryfs")), "exists": os.path.isfile(os.path.join(self.vault, "cryfs.config")),
             "mounted": mounted, "waitSeconds": wait, "state": state, "error": self._error if state == "error" else "",
             "notice": self._notice, **self.location()}
        if not s["installed"]:
            s["installHint"] = install_hint()
        return s

    def _begin(self, op: str) -> None:
        if not self._op_lock.acquire(blocking=False):
            raise VaultError("Another vault action is still running")
        self._op = op

    def _end(self) -> None:
        self._op = ""
        self._op_lock.release()

    def unlock(self, password) -> dict:
        s = self.status()
        if not s["installed"]:
            raise VaultError(f"CryFS is not installed. Install it with: {s['installHint']}")
        if not s["exists"]:
            raise VaultError("Vault not found")  # also guards against cryfs creating a NEW vault in an empty folder
        if s["mounted"]:
            return s
        if s["waitSeconds"]:
            raise VaultError(f"Too many wrong attempts. Try again in {s['waitSeconds']}s.")
        if not isinstance(password, str) or not password or len(password) > 1024 or "\n" in password or "\0" in password:
            raise VaultError("Enter your password")
        self._begin("unlocking")
        try:
            return self._unlock(password)
        except VaultError as e:
            self._error = str(e)
            raise
        finally:
            self._end()

    def _unlock(self, password) -> dict:
        self._clear_stale_mount()
        os.makedirs(self.mount, mode=0o700, exist_ok=True)
        env = {**os.environ, "CRYFS_FRONTEND": "noninteractive", "CRYFS_NO_UPDATE_CHECK": "true"}
        # cryfs daemonizes: never hand it our output pipes (it could block us until unmount). Its output goes to an
        # anonymous private file instead, only so a failure can be explained; it never contains the password.
        with tempfile.TemporaryFile("w+") as log:
            try:
                r = self._run([self._which("cryfs"), self.vault, self.mount], input=password + "\n", text=True,
                              stdout=log, stderr=subprocess.STDOUT, timeout=120, env=env)
            except subprocess.TimeoutExpired:
                raise VaultError("Unlocking timed out")
            reason = self._reason(log)
        for _ in range(MOUNT_WAIT_S * 10):  # cryfs daemonizes: the mount can appear well after it exits (slow on debug builds)
            if r.returncode != 0 or self._ismount(self.mount):
                break
            self._sleep(0.1)
        if r.returncode != 0 or not self._ismount(self.mount):
            if r.returncode == WRONG_PASSWORD:
                self._fails += 1
                if self._fails >= MAX_FAILS:
                    self._fails, self._locked_until = 0, self._clock() + LOCKOUT_S
                raise VaultError("Wrong password")
            if r.returncode == 0:
                raise VaultError("The password was accepted but the folder did not mount" + (f": {reason}" if reason else " (is FUSE available?)"))
            raise VaultError(f"Could not unlock the vault (code {r.returncode})")
        self._fails, self._error = 0, ""
        self._was_mounted = True
        self._op = ""
        return self.status()

    def _clear_stale_mount(self) -> None:
        """A cryfs that died uncleanly leaves a dead mount ("Transport endpoint is not connected") that blocks mounting."""
        try:
            os.stat(self.mount)
        except OSError as e:
            if e.errno == errno.ENOTCONN:
                self._run([self._which("fusermount3") or "fusermount", "-uz", self.mount], capture_output=True, timeout=20)

    @staticmethod
    def _reason(log) -> str:
        """The last line of cryfs/fusermount output that says what went wrong (no password is ever in it)."""
        try:
            log.seek(0)
            lines = [ln.strip() for ln in log.read().splitlines()]
        except (OSError, ValueError):
            return ""
        bad = [ln for ln in lines if re.search(r"error|fail|cannot|can't|denied|not empty|not permitted|fusermount", ln, re.I)]
        return re.sub(r"\s+", " ", bad[-1])[:200] if bad else ""

    def busy_files(self) -> list:
        return self._files(self.mount) if self._ismount(self.mount) else []

    def lock(self) -> dict:
        """Unmount safely. Never forced: if programs still use the vault this refuses and says which, and the vault is only
        reported locked once the mount has really gone."""
        self._begin("locking")
        try:
            if self._ismount(self.mount):
                busy = self._files(self.mount)
                if busy:
                    names = ", ".join(sorted({b["name"] for b in busy})[:5])
                    raise VaultError(f"Can't lock yet - still in use by: {names}. Close them and try again.")
                tool = self._which("cryfs-unmount")
                cmd = [tool, self.mount] if tool else [self._which("fusermount3") or self._which("fusermount") or "fusermount", "-u", self.mount]
                r = self._run(cmd, capture_output=True, text=True, timeout=60)
                for _ in range(20):    # the mount can take a moment to disappear
                    if not self._ismount(self.mount):
                        break
                    self._sleep(0.1)
                if r.returncode != 0 or self._ismount(self.mount):
                    raise VaultError("Could not lock - the vault is still mounted. Close files open in the vault and try again")
            self._error, self._was_mounted = "", False
        except VaultError as e:
            self._error = str(e)
            raise
        finally:
            self._end()
        return self.status()

    def open_folder(self) -> None:
        if not self._ismount(self.mount):
            raise VaultError("The vault is locked")
        self._spawn(["xdg-open", self.mount])
