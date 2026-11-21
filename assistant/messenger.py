"""Send a Teams message for the user: open the chat with the text already in the box (Teams' own link format), bring the Teams window to
the front, and — only when that is verified — press Return through the RemoteDesktop portal.

Sending a message is hard to take back, so the caller (Assistant) has already read it back and got a spoken "yes". Even then Return is
pressed only if (1) the user has granted the keyboard permission, (2) Teams for Linux handles the link, and (3) KWin confirms that the Teams
window is the active one both after it opened and right before the key press. Otherwise the chat is left open with the message ready, and
Nova says so."""
import re
import subprocess
import time
import uuid
from dataclasses import dataclass
from urllib.parse import quote

from assistant import log
from core.remotekeys import KeyboardUnavailable, PortalKeyboard

MAX_BODY_CHARS = 500
FOCUS_TIMEOUT_S = 15
COMPOSE_SETTLE_S = 3.5            # the chat has to load and show the message before Return means "send"
_EMAIL_FOR_URL = re.compile(r"^[A-Za-z0-9._%+\-']+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}$")

# Constant script; only the random marker differs per run, so old journal lines are never mistaken for this run's answer.
TEAMS_FOCUS_SCRIPT = """
(function () {
  var MARK = "NOVATEAMS %(mark)s";
  function isTeams(w) {
    var c = String(w.resourceClass || "").toLowerCase(), d = String(w.desktopFileName || "").toLowerCase();
    return c.indexOf("teams_for_linux") >= 0 || d.indexOf("teams_for_linux") >= 0 || c.indexOf("teams-for-linux") >= 0;
  }
  function bring(w) {
    if (!w || !isTeams(w) || !w.normalWindow || w.frameGeometry.width <= 1) return;
    try { if (w.minimized) w.minimized = false; workspace.activeWindow = w; } catch (e) { return; }
    if (w.active) print(MARK + " active");
  }
  workspace.windowList().forEach(bring);
  workspace.windowAdded.connect(function (w) {
    bring(w);
    try { w.captionChanged.connect(function () { bring(w); }); } catch (e) {}
    try { w.frameGeometryChanged.connect(function () { bring(w); }); } catch (e) {}
    try { w.activeChanged.connect(function () { if (isTeams(w) && w.active) print(MARK + " active"); }); } catch (e) {}
  });
})();
"""
PLUGIN = "nova-teams-focus"


def teams_link(email: str, body: str) -> str:
    """msteams:/l/chat/0/0?users=<email>&message=<text>. Both values are percent-encoded; the e-mail must look like one."""
    if not _EMAIL_FOR_URL.fullmatch(email) or not body.strip() or len(body) > MAX_BODY_CHARS:
        raise ValueError("bad message")
    return f"msteams:/l/chat/0/0?users={quote(email, safe='@')}&message={quote(body.strip(), safe='')}"


@dataclass(frozen=True)
class Sent:
    ok: bool
    sent: bool                # was Return actually pressed?
    say: str


class Messenger:
    def __init__(self, run=subprocess.run, popen=subprocess.Popen, keyboard=None, sleep=time.sleep, clock=time.monotonic, script_dir=None):
        self._run, self._popen, self._sleep, self._clock = run, popen, sleep, clock
        self._keyboard = keyboard or PortalKeyboard()
        self._dir = script_dir

    # ---- pieces (each easy to fake) ----
    def teams_handles_links(self) -> bool:
        try:
            r = self._run(["xdg-mime", "query", "default", "x-scheme-handler/msteams"], capture_output=True, text=True, timeout=3)
        except (OSError, subprocess.TimeoutExpired):
            return False
        return "teams" in r.stdout.lower()

    def _busctl(self, *args):
        try:
            r = self._run(["busctl", "--user", "call", "org.kde.KWin", *args], capture_output=True, text=True, timeout=5)
        except (OSError, subprocess.TimeoutExpired):
            return None
        return r.stdout if r.returncode == 0 else None

    def _journal_has(self, mark: str) -> bool:
        try:
            r = self._run(["journalctl", "--user", "-o", "cat", "--since", "-60 sec"], capture_output=True, text=True, timeout=5)
        except (OSError, subprocess.TimeoutExpired):
            return False
        return f"NOVATEAMS {mark} active" in r.stdout

    def teams_in_front(self, timeout: float) -> bool:
        """Ask KWin to bring Teams forward, and wait until it reports Teams as the active window. False on any doubt."""
        import os
        from pathlib import Path
        from core.kwin import script_path
        mark = uuid.uuid4().hex
        path = (Path(self._dir) if self._dir else script_path().parent) / f"nova-teams-focus-{mark[:8]}.js"
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "w") as f:
                f.write(TEAMS_FOCUS_SCRIPT % {"mark": mark})
        except OSError:
            return False
        try:
            self._busctl("/Scripting", "org.kde.kwin.Scripting", "unloadScript", "s", PLUGIN)
            m = re.match(r"i\s+(-?\d+)", self._busctl("/Scripting", "org.kde.kwin.Scripting", "loadScript", "ss", str(path), PLUGIN) or "")
            if not m or int(m.group(1)) < 0 or self._busctl(f"/Scripting/Script{m.group(1)}", "org.kde.kwin.Script", "run") is None:
                return False
            deadline = self._clock() + timeout
            while self._clock() < deadline:
                self._sleep(0.5)
                if self._journal_has(mark):
                    return True
            return False
        finally:
            self._busctl("/Scripting", "org.kde.kwin.Scripting", "unloadScript", "s", PLUGIN)
            path.unlink(missing_ok=True)

    # ---- the whole job ----
    def send_teams(self, name: str, email: str, body: str) -> Sent:
        try:
            link = teams_link(email, body)
        except ValueError:
            return Sent(False, False, "I can't send that message")
        if not self.teams_handles_links():
            return Sent(False, False, "Teams for Linux isn't set up to open chat links on this computer")
        try:
            self._popen(["xdg-open", link], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        except OSError:
            return Sent(False, False, "I couldn't open Teams")
        log.get().info("opened Teams chat with %s (message of %d characters)", name, len(body))
        ready = f"I opened the chat with {name} and your message is ready"
        if not self._keyboard.has_permission():
            return Sent(True, False, f"{ready}. Press Enter to send it. To let me press Enter for you, run the keyboard setup once")
        if not self.teams_in_front(FOCUS_TIMEOUT_S):
            return Sent(True, False, f"{ready}, but I couldn't confirm Teams is in front. Press Enter to send it")
        self._sleep(COMPOSE_SETTLE_S)
        if not self.teams_in_front(5):                        # right before the key press: is Teams STILL the active window?
            return Sent(True, False, f"{ready}, but Teams lost focus. Press Enter to send it")
        try:
            self._keyboard.press_return()
        except KeyboardUnavailable as e:
            log.get().warning("could not press Return: %s", e)
            return Sent(True, False, f"{ready}, but {e}. Press Enter to send it")
        log.get().info("pressed Return in Teams for the chat with %s", name)
        return Sent(True, True, f"Sent your message to {name} on Teams")
