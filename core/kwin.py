"""Hides NOVA's windows from screen capture/sharing and pins the floating pill on KDE Plasma.

Wayland apps cannot do this themselves, so NOVA loads a small constant KWin script (no user input is
ever put into it). KWin 6 exposes a writable per-window `excludeFromCapture`; KWin's own screencasts
(portal sharing in browsers/Zoom/Teams, OBS, NOVA's recorder) then leave the window out.
Switching it off runs a second constant script that hands every NOVA window back to normal at once (KWin keeps the
flag on a window until told otherwise, so merely unloading the script would leave windows hidden until a restart).
X11/XWayland capture tools are not affected by this."""
import os
import re
import subprocess
from pathlib import Path

PLUGIN = "nova-stealth"
PILL_TITLE = "NOVA Pill"

_WINDOW_TESTS = """
  var PILL = "%(pill)s";
  function isNova(w) {
    var c = String(w.resourceClass || "").toLowerCase(), d = String(w.desktopFileName || "").toLowerCase();
    return c === "nova" || d === "nova";
  }
  function isPill(w) { return isNova(w) && String(w.caption) === PILL; }
""" % {"pill": PILL_TITLE}

SCRIPT = """
(function () {
""" + _WINDOW_TESTS + """
  var moved = {}, saved = null;
  // Top-centre until the user drags the pill; then wherever they put it. KWin may place the window again after
  // we did, so this runs on every geometry change (a no-op once it is already in the right spot).
  function place(w) {
    var key = String(w.internalId), g = w.frameGeometry;
    if (w.move || w.resize || moved[key] || g.width <= 1) return;
    var a = workspace.clientArea(KWin.MaximizeArea, w);
    var x = saved ? saved.x : Math.round(a.x + (a.width - g.width) / 2), y = saved ? saved.y : a.y + 8;
    if (Math.abs(g.x - x) > 1 || Math.abs(g.y - y) > 1) w.frameGeometry = { x: x, y: y, width: g.width, height: g.height };
  }
  function apply(w) {
    if (!w || !isNova(w)) return;
    w.excludeFromCapture = true;                       // never visible in recordings or screen sharing
    if (!isPill(w)) return;
    w.keepAbove = true; w.skipTaskbar = true; w.skipPager = true; w.skipSwitcher = true;
    place(w);
  }
  workspace.windowList().forEach(apply);
  workspace.windowAdded.connect(function (w) {
    apply(w);
    try { w.captionChanged.connect(function () { apply(w); }); } catch (e) {}
    try { w.frameGeometryChanged.connect(function () { if (isPill(w)) place(w); }); } catch (e) {}
    try { w.interactiveMoveResizeFinished.connect(function () {
      if (isPill(w)) { moved[String(w.internalId)] = true; saved = { x: w.frameGeometry.x, y: w.frameGeometry.y }; }
    }); } catch (e) {}
  });
})();
"""

RELEASE_SCRIPT = """
(function () {
""" + _WINDOW_TESTS + """
  workspace.windowList().forEach(function (w) {
    if (!isNova(w)) return;
    w.excludeFromCapture = false;
    if (!isPill(w)) return;
    w.keepAbove = false; w.skipTaskbar = false; w.skipPager = false; w.skipSwitcher = false;
  });
})();
"""


def script_path() -> Path:
    base = os.environ.get("XDG_RUNTIME_DIR") or str(Path.home() / ".cache" / "nova")
    return Path(base) / "nova-stealth.js"


class Stealth:
    def __init__(self, run=subprocess.run, path=None):
        self._run, self._path, self.loaded = run, Path(path) if path else script_path(), False

    def _busctl(self, *args):
        try:
            r = self._run(["busctl", "--user", "call", "org.kde.KWin", *args], capture_output=True, text=True, timeout=5)
        except (OSError, subprocess.TimeoutExpired):
            return None
        return r.stdout if r.returncode == 0 else None

    def _unload(self) -> None:
        self._busctl("/Scripting", "org.kde.kwin.Scripting", "unloadScript", "s", PLUGIN)

    def _start(self, source: str) -> str:
        """Load `source` into KWin under our plugin name and run it. Returns "" on success, else why it failed."""
        self._path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(self._path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            f.write(source)
        self._unload()                                      # replace a stale copy
        out = self._busctl("/Scripting", "org.kde.kwin.Scripting", "loadScript", "ss", str(self._path), PLUGIN)
        m = re.match(r"i\s+(-?\d+)", out or "")
        if not m or int(m.group(1)) < 0:
            return "Could not talk to KWin (is this KDE Plasma?)."
        if self._busctl(f"/Scripting/Script{m.group(1)}", "org.kde.kwin.Script", "run") is None:
            return "KWin loaded the script but would not run it."
        return ""

    def enable(self) -> dict:
        problem = self._start(SCRIPT)
        self.loaded = not problem
        if problem:
            return {"ok": False, "message": f"{problem} You can still hide a window manually: "
                    "right-click its title bar → More Actions → Exclude from Capture."}
        return {"ok": True, "message": "NOVA windows are hidden from screen capture and sharing."}

    def disable(self) -> dict:
        """Stop hiding NOVA, right now: windows that are already open are handed back to normal as well."""
        if not self.loaded:
            return {"ok": True, "message": "NOVA windows are visible to screen capture."}
        problem = self._start(RELEASE_SCRIPT)
        self._unload()
        self._path.unlink(missing_ok=True)
        if problem:
            return {"ok": False, "message": f"{problem} Open windows may stay hidden until NOVA restarts, or use "
                    "right-click → More Actions → Exclude from Capture on them."}
        self.loaded = False
        return {"ok": True, "message": "NOVA windows are visible to screen capture again."}
