"""Look through the apps that are open, and switch to one — through KWin, the only thing that can see windows on Wayland.

Reading works by loading a constant KWin script that prints one JSON line per window to the journal, tagged with a random marker, which is
then read back (the same mechanism assistant.messenger uses). Switching asks KWin to activate one window by the id it reported."""
import json
import os
import re
import subprocess
import time
import uuid
from dataclasses import dataclass
from difflib import SequenceMatcher
from pathlib import Path

PLUGIN = "nova-windows"
WAIT_S = 4
_UUID = re.compile(r"^\{?[0-9A-Fa-f-]{36}\}?$")
_SELF = ("NOVA Assistant", "NOVA Pill")
_FIELDS = ('"i": String(w.internalId), "c": String(w.caption), "k": String(w.resourceClass), "d": String(w.desktopFileName), '
           '"a": w.active, "m": w.minimized')

LIST_SCRIPT = """
(function () {
  workspace.windowList().forEach(function (w) {
    if (!w.normalWindow || w.skipTaskbar && !w.active) return;
    print("NOVAWIN %(mark)s " + JSON.stringify({%(fields)s}));
  });
  print("NOVAWIN %(mark)s END");
})();
"""
FOCUS_SCRIPT = """
(function () {
  workspace.windowList().forEach(function (w) {
    if (String(w.internalId) !== "%(id)s") return;
    if (w.minimized) w.minimized = false;
    workspace.activeWindow = w;
  });
})();
"""


@dataclass(frozen=True)
class Win:
    id: str
    title: str
    app: str            # friendly name: "Google Chrome", "Visual Studio Code"
    active: bool
    minimized: bool


def _tidy_class(resource_class: str) -> str:
    tail = re.split(r"[./]", resource_class.strip())[-1] or resource_class
    return re.sub(r"[-_]+", " ", tail).strip().title()


class WindowManager:
    def __init__(self, index=None, run=subprocess.run, sleep=time.sleep, clock=time.monotonic, script_dir=None):
        self._index, self._run, self._sleep, self._clock, self._dir = index, run, sleep, clock, script_dir

    # ---- KWin plumbing ----
    def _busctl(self, *args):
        try:
            r = self._run(["busctl", "--user", "call", "org.kde.KWin", *args], capture_output=True, text=True, timeout=5)
        except (OSError, subprocess.TimeoutExpired):
            return None
        return r.stdout if r.returncode == 0 else None

    def _run_script(self, source: str) -> bool:
        from core.kwin import script_path
        path = (Path(self._dir) if self._dir else script_path().parent) / f"nova-windows-{uuid.uuid4().hex[:8]}.js"
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "w") as f:
                f.write(source)
        except OSError:
            return False
        try:
            self._busctl("/Scripting", "org.kde.kwin.Scripting", "unloadScript", "s", PLUGIN)
            m = re.match(r"i\s+(-?\d+)", self._busctl("/Scripting", "org.kde.kwin.Scripting", "loadScript", "ss", str(path), PLUGIN) or "")
            return bool(m and int(m.group(1)) >= 0 and self._busctl(f"/Scripting/Script{m.group(1)}", "org.kde.kwin.Script", "run") is not None)
        finally:
            self._after_run = path

    def _cleanup(self) -> None:
        self._busctl("/Scripting", "org.kde.kwin.Scripting", "unloadScript", "s", PLUGIN)
        getattr(self, "_after_run", Path("/nonexistent")).unlink(missing_ok=True)

    def _journal(self, mark: str) -> list:
        try:
            r = self._run(["journalctl", "--user", "-o", "cat", "--since", "-30 sec"], capture_output=True, text=True, timeout=5)
        except (OSError, subprocess.TimeoutExpired):
            return []
        return [line.split(f"NOVAWIN {mark} ", 1)[1] for line in r.stdout.splitlines() if f"NOVAWIN {mark} " in line]

    # ---- public ----
    def _friendly(self, resource_class: str, desktop_file: str) -> str:
        if self._index is not None:
            wanted = {desktop_file.lower(), resource_class.lower()} - {""}
            apps = list(getattr(self._index, "_apps", ()))
            exact = [a for a in apps if a.desktop_id.lower().removesuffix(".desktop") in wanted]       # the window names its own launcher
            by_binary = [a for a in apps if a.binary.lower() in wanted]                                  # several apps can share a program…
            for group in (exact, by_binary):
                if group:
                    return min(group, key=lambda a: (len(a.name.split()), len(a.name))).name           # …then the plainest name wins ("Google Chrome")
        return _tidy_class(resource_class or desktop_file)

    def list_windows(self) -> list:
        """Every normal window except NOVA's own, active one first. [] when KWin cannot be asked."""
        mark = uuid.uuid4().hex
        if not self._run_script(LIST_SCRIPT % {"mark": mark, "fields": _FIELDS}):
            self._cleanup()
            return []
        try:
            deadline, lines = self._clock() + WAIT_S, []
            while self._clock() < deadline:
                self._sleep(0.3)
                lines = self._journal(mark)
                if "END" in lines:
                    break
        finally:
            self._cleanup()
        wins = []
        for line in lines:
            if line == "END":
                continue
            try:
                d = json.loads(line)
            except ValueError:
                continue
            if d.get("c") in _SELF:
                continue
            wins.append(Win(str(d["i"]), str(d["c"]), self._friendly(str(d.get("k", "")), str(d.get("d", ""))), bool(d.get("a")), bool(d.get("m"))))
        return sorted(wins, key=lambda w: (not w.active, w.app.lower()))

    def find(self, query: str, windows=None):
        """The window `query` most plausibly means ("chrome", "the terminal", "teams"), or None."""
        windows = self.list_windows() if windows is None else windows
        q = re.sub(r"[^a-z0-9 ]", "", query.lower()).replace("the ", "").strip()
        if not q:
            return None

        def score(w: Win) -> float:
            names = [w.app.lower(), w.title.lower()]
            best = max((1.0 if q == n else 0.9 if n.startswith(q) else 0.8 if q in n.split() or q in n else SequenceMatcher(None, q, n).ratio()) for n in names)
            return best + (0.01 if w.active else 0)
        ranked = sorted(windows, key=score, reverse=True)
        return ranked[0] if ranked and score(ranked[0]) >= 0.72 else None

    def focus(self, win: Win) -> bool:
        """Bring `win` (from list_windows) to the front. The id is checked to be a UUID before it goes anywhere near a script."""
        if not _UUID.match(win.id):
            return False
        ok = self._run_script(FOCUS_SCRIPT % {"id": win.id})
        self._sleep(0.4)
        self._cleanup()
        return ok

    @staticmethod
    def describe(windows: list) -> str:
        """"You have 5 apps open: Google Chrome (3 windows), Visual Studio Code, Teams for Linux, Konsole. You're in Visual Studio Code.\""""
        if not windows:
            return "I couldn't see any open windows"
        counts = {}
        for w in windows:
            counts[w.app] = counts.get(w.app, 0) + 1
        parts = [f"{a} ({n} windows)" if n > 1 else a for a, n in counts.items()]
        active = next((w.app for w in windows if w.active), "")
        n = len(counts)
        head = f"You have {n} app{'s' if n != 1 else ''} open: " + (", ".join(parts[:-1]) + (" and " if n > 1 else "") + parts[-1])
        return head + (f". You're in {active}" if active else "")
