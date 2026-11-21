"""Google's sign-in refuses every embedded browser, so sites that need it (Gmail, Drive, Docs, Calendar...) run in a REAL Chrome app window
(`google-chrome --app=<address>`, your own Chrome profile and logins) that KWin keeps exactly over the page area of NOVA's Web Apps tab.

Wayland gives an app no say over where its windows go, so a small KWin script does the placing. The script's only variable parts are a host name
checked against a strict pattern and four whole numbers; nothing else ever reaches it."""
import json
import os
import re
import shutil
import subprocess
from pathlib import Path

from core.kwin import script_path

PLUGIN = "nova-chromedock"
_HOST = re.compile(r"[a-z0-9]([a-z0-9.-]{0,251}[a-z0-9])?\Z")
CHROME_NAMES = ("google-chrome-stable", "google-chrome", "chromium", "chromium-browser")

SCRIPT = """
(function () {
  var P = %(params)s;
  function nova(w) { return w.pid === P.pid && String(w.caption) === "NOVA" && w.normalWindow; }
  function chrome(w) {
    var c = String(w.resourceClass || "").toLowerCase();
    return c.indexOf("chrome-") === 0 && c.indexOf(P.host) >= 0;
  }
  function find(test) { var l = workspace.windowList(); for (var i = 0; i < l.length; i++) if (test(l[i])) return l[i]; return null; }
  function place() {
    var n = find(nova), c = find(chrome);
    if (!n || !c || n.minimized) return;
    var g = n.clientGeometry;
    c.noBorder = true; c.skipTaskbar = true; c.skipSwitcher = true; c.keepAbove = true; c.minimized = false;
    var want = { x: g.x + P.x, y: g.y + P.y, width: P.w, height: P.h }, f = c.frameGeometry;
    if (Math.abs(f.x - want.x) > 1 || Math.abs(f.y - want.y) > 1 || Math.abs(f.width - want.width) > 1 || Math.abs(f.height - want.height) > 1) c.frameGeometry = want;
  }
  function follow(w) {
    if (nova(w)) {
      try { w.frameGeometryChanged.connect(place); } catch (e) {}
      try { w.minimizedChanged.connect(function () { var c = find(chrome); if (c) c.minimized = w.minimized; if (!w.minimized) place(); }); } catch (e) {}
    }
    if (chrome(w)) {
      try { w.frameGeometryChanged.connect(place); } catch (e) {}
      try { w.captionChanged.connect(place); } catch (e) {}
      place();
    }
  }
  workspace.windowList().forEach(follow);
  workspace.windowAdded.connect(function (w) { follow(w); place(); });
  // Above NOVA while you work in NOVA; back to normal as soon as another program is in front, so it never covers your other windows.
  workspace.windowActivated.connect(function (a) {
    var c = find(chrome);
    if (!c) return;
    if (a && (nova(a) || chrome(a))) { c.keepAbove = true; place(); } else { c.keepAbove = false; }
  });
  place();
})();
"""
HIDE_SCRIPT = """
(function () {
  var l = workspace.windowList();
  for (var i = 0; i < l.length; i++) {
    var c = String(l[i].resourceClass || "").toLowerCase();
    if (c.indexOf("chrome-") === 0 && c.indexOf(%(host)s) >= 0) { %(action)s }
  }
})();
"""


class ChromeDock:
    def __init__(self, run=subprocess.run, popen=subprocess.Popen, which=shutil.which, pid=None, path=None):
        self._run, self._popen, self._which = run, popen, which
        self._pid = os.getpid() if pid is None else pid
        self._plugin = f"{PLUGIN}-{self._pid}"
        self._path = Path(path) if path else script_path().with_name(f"{self._plugin}.js")
        self._launched: set = set()

    def chrome(self):
        return next((p for p in map(self._which, CHROME_NAMES) if p), None)

    def available(self) -> bool:
        return bool(self.chrome() and self._which("busctl") and os.environ.get("XDG_CURRENT_DESKTOP", "KDE").upper().find("KDE") >= 0)

    # ---- KWin plumbing
    def _busctl(self, *args):
        try:
            r = self._run(["busctl", "--user", "call", "org.kde.KWin", *args], capture_output=True, text=True, timeout=5)
        except (OSError, subprocess.TimeoutExpired):
            return None
        return r.stdout if r.returncode == 0 else None

    def _load(self, source: str, run_once_and_unload: bool = False) -> bool:
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            fd = os.open(self._path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "w") as f:
                f.write(source)
        except OSError:
            return False
        self._busctl("/Scripting", "org.kde.kwin.Scripting", "unloadScript", "s", self._plugin)       # replace the previous placement
        m = re.match(r"i\s+(-?\d+)", self._busctl("/Scripting", "org.kde.kwin.Scripting", "loadScript", "ss", str(self._path), self._plugin) or "")
        ok = bool(m and int(m.group(1)) >= 0 and self._busctl(f"/Scripting/Script{m.group(1)}", "org.kde.kwin.Script", "run") is not None)
        if run_once_and_unload:
            self._busctl("/Scripting", "org.kde.kwin.Scripting", "unloadScript", "s", self._plugin)
        return ok

    @staticmethod
    def _host(url: str) -> str:
        from urllib.parse import urlsplit
        host = (urlsplit(url).hostname or "").lower()
        if urlsplit(url).scheme != "https" or not _HOST.match(host):
            raise ValueError("not a plain https address")
        return host

    # ---- API
    def show(self, app_id: str, url: str, x: int, y: int, w: int, h: int) -> bool:
        """Put the app's Chrome window over the rectangle (x, y, w, h) of NOVA's window, starting Chrome if needed."""
        host = self._host(url)
        chrome = self.chrome()
        if not chrome:
            return False
        if app_id not in self._launched:
            try:
                self._popen([chrome, f"--app={url}"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
            except OSError:
                return False
            self._launched.add(app_id)
        params = json.dumps({"pid": int(self._pid), "host": host, "x": int(x), "y": int(y), "w": max(50, int(w)), "h": max(50, int(h))})
        return self._load(SCRIPT % {"params": params})

    def hide(self, url: str) -> None:
        """Tuck the Chrome window away (its page keeps running): minimised, and no longer kept over NOVA."""
        self._load(HIDE_SCRIPT % {"host": json.dumps(self._host(url)), "action": "l[i].keepAbove = false; l[i].minimized = true;"}, run_once_and_unload=True)

    def close(self, app_id: str, url: str) -> None:
        self._launched.discard(app_id)
        self._load(HIDE_SCRIPT % {"host": json.dumps(self._host(url)), "action": "l[i].closeWindow();"}, run_once_and_unload=True)

    def shutdown(self) -> None:
        self._busctl("/Scripting", "org.kde.kwin.Scripting", "unloadScript", "s", self._plugin)
        self._path.unlink(missing_ok=True)
