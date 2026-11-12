"""External programs NOVA relies on (CryFS, Docker, ffmpeg...). One place that finds them, lets the person point NOVA at
a copy it can't see on its own, and installs missing ones with the distro's package manager.
Installing runs `pkexec <package manager> install <packages>` with package names from the fixed CATALOG below, never from
the UI, so the web page cannot make NOVA install or run anything else."""
import glob
import os
import shlex
import shutil
import subprocess
import threading
from pathlib import Path



class DepsError(ValueError):
    """Message is safe to show to the user."""


ApiError = DepsError
# id -> what it is for, the program names to look for, and the package per package manager.
CATALOG = {
    "docker": {"label": "Docker", "purpose": "Containers page and Home summary", "exes": ["docker"],
               "pkg": {"zypper": ["docker"], "apt": ["docker.io"], "dnf": ["docker"], "pacman": ["docker"]},
               "after": "After installing, start it with: sudo systemctl enable --now docker, and add yourself to the docker group "
                        "(sudo usermod -aG docker $USER), then log out and in again."},
    "cryfs": {"label": "CryFS", "purpose": "Private vault", "exes": ["cryfs"],
              "pkg": {"zypper": ["cryfs"], "apt": ["cryfs"], "dnf": ["cryfs"], "pacman": ["cryfs"]}, "after": ""},
    "ffmpeg": {"label": "ffmpeg", "purpose": "Music visualizer, meeting recordings, call listening", "exes": ["ffmpeg"],
               "pkg": {"zypper": ["ffmpeg"], "apt": ["ffmpeg"], "dnf": ["ffmpeg-free"], "pacman": ["ffmpeg"]},
               "after": "On openSUSE this may need the Packman repository for full codec support."},
    "pactl": {"label": "PulseAudio tools (pactl)", "purpose": "Choosing audio sources for recording", "exes": ["pactl"],
              "pkg": {"zypper": ["pulseaudio-utils"], "apt": ["pulseaudio-utils"], "dnf": ["pulseaudio-utils"], "pacman": ["libpulse"]}, "after": ""},
    "xdg-open": {"label": "xdg-utils", "purpose": "Opening files and folders in other apps", "exes": ["xdg-open"],
                 "pkg": {"zypper": ["xdg-utils"], "apt": ["xdg-utils"], "dnf": ["xdg-utils"], "pacman": ["xdg-utils"]}, "after": ""},
}
MANAGERS = (("zypper", ["zypper", "--non-interactive", "install"]), ("apt", ["apt-get", "install", "-y"]),
            ("dnf", ["dnf", "install", "-y"]), ("pacman", ["pacman", "-S", "--noconfirm"]))
EXTRA_DIRS = ["/usr/sbin", "/sbin", "/usr/local/bin", "/usr/local/sbin", "/snap/bin", "/var/lib/flatpak/exports/bin",
              "~/.local/bin", "~/bin", "~/.local/share/flatpak/exports/bin", "/usr/libexec"] + sorted(glob.glob("/opt/*/bin"))


def _executable(p: str) -> bool:
    return os.path.isfile(p) and os.access(p, os.X_OK)


class Deps:
    def __init__(self, settings=None, which=shutil.which, run=subprocess.run):
        self._settings, self._which, self._run = settings, which, run
        self._job = {"id": "", "state": "idle", "message": ""}
        self._lock = threading.Lock()

    # ---- finding
    def _custom(self, dep: str) -> str:
        if self._settings is None:
            return ""
        p = self._settings.get(f"bin_{dep}")
        return p if p and _executable(p) else ""

    def find(self, dep: str):
        """Full path of a catalog program, or None. A location the person chose wins over the system's."""
        if dep not in CATALOG:
            return None
        return self._custom(dep) or self._which(CATALOG[dep]["exes"][0]) or next(
            (str(Path(d).expanduser() / CATALOG[dep]["exes"][0]) for d in EXTRA_DIRS if _executable(str(Path(d).expanduser() / CATALOG[dep]["exes"][0]))), None)

    def which(self, name: str):
        """Drop-in for shutil.which: honours a chosen location for catalog programs, and finds helper programs that sit
        next to them (cryfs-unmount beside cryfs)."""
        if name in CATALOG:
            return self.find(name)
        custom = self._custom("cryfs") if name.startswith("cryfs") else ""
        if custom and _executable(os.path.join(os.path.dirname(custom), name)):
            return os.path.join(os.path.dirname(custom), name)
        return self._which(name)

    def resolve(self, name: str) -> str:
        """For argv lists: the chosen path if the person set one, otherwise the plain name (unchanged behaviour)."""
        return self._custom(name) or name

    def search(self, dep: str) -> list:
        self._known(dep)
        names = CATALOG[dep]["exes"]
        dirs = [d for d in os.environ.get("PATH", "").split(os.pathsep) if d] + [str(Path(d).expanduser()) for d in EXTRA_DIRS]
        seen, out = set(), []
        for d in dirs:
            for n in names:
                p = os.path.realpath(os.path.join(d, n))
                if p not in seen and _executable(p):
                    seen.add(p)
                    out.append(os.path.join(d, n))
        return out

    # ---- choosing
    @staticmethod
    def _known(dep) -> None:
        if dep not in CATALOG:
            raise ApiError("Unknown program")

    def locate(self, dep: str, path) -> dict:
        """Remember where the person says the program is (a file, or the folder that contains it)."""
        self._known(dep)
        if not isinstance(path, str) or not path.strip() or "\0" in path or len(path) > 4096:
            raise ApiError("Enter the full path")
        p = os.path.expanduser(path.strip())
        if not os.path.isabs(p):
            raise ApiError("Enter the full path, starting with /")
        if os.path.isdir(p):
            p = next((os.path.join(p, n) for n in CATALOG[dep]["exes"] if _executable(os.path.join(p, n))), p)
        if not os.path.exists(p):
            raise ApiError("That path doesn't exist")
        if not _executable(p):
            raise ApiError(f"That isn't a program you can run (looking for {CATALOG[dep]['exes'][0]})")
        if os.path.basename(os.path.realpath(p)) not in CATALOG[dep]["exes"] and os.path.basename(p) not in CATALOG[dep]["exes"]:
            raise ApiError(f"That file isn't {CATALOG[dep]['exes'][0]}")
        self._settings.set(f"bin_{dep}", p)
        return self.item(dep)

    def forget(self, dep: str) -> dict:
        self._known(dep)
        self._settings.set(f"bin_{dep}", "")
        return self.item(dep)

    # ---- installing
    def manager(self):
        for name, base in MANAGERS:
            if self._which(base[0]):
                return name, base
        return None

    def command(self, dep: str):
        m = self.manager()
        if not m or m[0] not in CATALOG[dep]["pkg"]:
            return None
        return ["pkexec", *m[1], *CATALOG[dep]["pkg"][m[0]]]

    def item(self, dep: str) -> dict:
        self._known(dep)
        c, cmd = CATALOG[dep], self.command(dep)
        path = self.find(dep)
        return {"id": dep, "label": c["label"], "purpose": c["purpose"], "found": path, "custom": bool(self._custom(dep)),
                "canInstall": bool(cmd and self._which("pkexec")), "command": "sudo " + shlex.join(cmd[1:]) if cmd else "",
                "note": c["after"]}

    def list(self) -> list:
        return [self.item(d) for d in CATALOG]

    def install_status(self) -> dict:
        return dict(self._job)

    def install(self, dep: str) -> dict:
        self._known(dep)
        cmd = self.command(dep)
        if not cmd or not self._which("pkexec"):
            raise ApiError("NOVA can't install this on your system. Use the command shown and run it in a terminal.")
        if not self._lock.acquire(blocking=False):
            raise ApiError("An install is already running")
        self._job = {"id": dep, "state": "running", "message": f"Installing {CATALOG[dep]['label']}… approve the password prompt"}
        threading.Thread(target=self._do_install, args=(dep, cmd), daemon=True, name="nova-install").start()
        return self.install_status()

    def _do_install(self, dep: str, cmd: list) -> None:
        try:
            r = self._run(cmd, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=900)
            if r.returncode == 126 or r.returncode == 127 and "dismissed" in (r.stderr or ""):
                msg = "The password prompt was cancelled."
            elif r.returncode != 0:
                tail = (r.stderr or r.stdout or "").strip().splitlines()[-1:] or [""]
                msg = f"The install did not finish (code {r.returncode}). {tail[0][:160]}"
            elif not self.find(dep):
                msg = "Installed, but NOVA still can't find it. Use Locate to point NOVA at it."
            else:
                self._job = {"id": dep, "state": "done", "message": f"{CATALOG[dep]['label']} is installed."}
                return
            self._job = {"id": dep, "state": "failed", "message": msg}
        except subprocess.TimeoutExpired:
            self._job = {"id": dep, "state": "failed", "message": "The install took too long and was stopped."}
        except OSError as e:
            self._job = {"id": dep, "state": "failed", "message": f"Could not start the installer: {e.strerror}"}
        finally:
            self._lock.release()


DEFAULT = Deps()   # replaced with the settings-backed instance at start-up (core/api.py)


def resolve(name: str) -> str:
    return DEFAULT.resolve(name)
