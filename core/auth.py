"""Who is using NOVA, and the unlock screen.

NOVA always runs as the normal desktop user (never as root). The lock screen asks for your admin password inside the
app and hands it straight to sudo to check; NOVA never stores or logs it. Until NOVA is
unlocked the engine refuses every request that comes from the web window except the few listed in OPEN."""
import os
import subprocess
import threading
import time

from core.bridge import ApiError

OPEN = {"app.ping", "app.restart", "profile.get", "profile.setup", "auth.unlock", "auth.lock"}   # usable while locked
NAME_MAX = 60
MAX_FAILS, LOCKOUT_S = 5, 30


def system_authenticate(password, run=subprocess.run) -> str:
    """Checks the account password with sudo (it only validates, nothing is run). Returns "" on success, otherwise a
    message safe to show. The password goes only to sudo's stdin: never argv, env, logs or disk."""
    if not isinstance(password, str) or not password or len(password) > 1024 or "\n" in password or "\0" in password:
        return "Enter your admin password."
    try:
        r = run(["sudo", "-S", "-k", "-v", "-p", ""], input=password + "\n", capture_output=True, text=True, timeout=30,
                env={**os.environ, "LC_ALL": "C"})
        if r.returncode == 0:
            run(["sudo", "-k"], capture_output=True, timeout=10)    # do not leave a sudo session open behind the check
            return ""
    except FileNotFoundError:
        return "sudo isn't installed, so NOVA can't check your password."
    except (OSError, subprocess.TimeoutExpired):
        return "Checking the password took too long. Try again."
    if "not in the sudoers" in (r.stderr or "") or "may not run sudo" in (r.stderr or ""):
        return "This account isn't an administrator."
    return "That didn't work - the admin password was wrong."


class Profile:
    def __init__(self, settings, authenticate=system_authenticate, clock=time.monotonic):
        self._s, self._auth, self._mu, self._clock = settings, authenticate, threading.Lock(), clock
        self._fails, self._locked_until = 0, 0.0
        self.unlocked = not self.lock_enabled          # a fresh start is locked whenever the lock is on

    @property
    def name(self) -> str:
        return self._s.get("profile_name")

    @property
    def lock_enabled(self) -> bool:
        return bool(self.name) and self._s.get("lock_enabled") == "1"

    def state(self) -> dict:
        return {"name": self.name, "needsSetup": not self.name, "lockEnabled": self.lock_enabled,
                "locked": self.lock_enabled and not self.unlocked}

    def _clean_name(self, raw) -> str:
        if not isinstance(raw, str) or not raw.strip():
            raise ApiError("Please type your name.")
        name = " ".join(raw.split())
        if len(name) > NAME_MAX or any(ord(c) < 32 for c in name):
            raise ApiError(f"Names can be up to {NAME_MAX} characters.")
        return name

    def setup(self, name, lock: bool) -> dict:
        if self.name:
            raise ApiError("NOVA is already set up. Change your name in Settings.")
        self._s.set("profile_name", self._clean_name(name))
        self._s.set("lock_enabled", "1" if lock else "0")
        self.unlocked = True          # you just set it up; the lock applies from the next start or "Lock now"
        return self.state()

    def update(self, name=None, lock=None) -> dict:
        if name is not None:
            self._s.set("profile_name", self._clean_name(name))
        if lock is not None:
            self._s.set("lock_enabled", "1" if lock else "0")
        return self.state()

    def lock(self) -> dict:
        if not self.lock_enabled:
            raise ApiError("The lock is turned off. Turn it on in Settings first.")
        self.unlocked = False
        return self.state()

    def unlock(self, password=None) -> dict:
        with self._mu:
            if self.lock_enabled and not self.unlocked:
                wait = int(self._locked_until - self._clock())
                if wait > 0:
                    raise ApiError(f"Too many wrong attempts. Try again in {wait}s.")
                msg = self._auth(password)
                if msg:
                    if msg.startswith("That didn't"):
                        self._fails += 1
                        if self._fails >= MAX_FAILS:
                            self._fails, self._locked_until = 0, self._clock() + LOCKOUT_S
                    raise ApiError(msg)
                self._fails = 0
            self.unlocked = True
        return self.state()

    def gate(self, method: str):
        """Returns an error message when the web window may not call `method` right now."""
        if method in OPEN or not self.lock_enabled or self.unlocked:
            return None
        return "NOVA is locked. Unlock it with your admin password first."
