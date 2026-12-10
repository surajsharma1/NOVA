"""What NOVA can actually do. Every action is a fixed argv list run WITHOUT a shell; the only user-controlled values are an app
launcher id taken from the installed-app index, a number, or a URL that is forced to http(s). Nothing runs as root: power and
network changes go through polkit, which already allows them for the logged-in user."""
import os
import re
import shutil
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote_plus, urlparse

from assistant.apps import AppIndex
from assistant.sites import site_for

RUN_TIMEOUT_S = 5
LAUNCH_WAIT_S = 1.5
SINK = "@DEFAULT_AUDIO_SINK@"
MAX_VOLUME = 1.0
_HOST = re.compile(r"^(?:[a-z0-9-]+\.)+[a-z]{2,}$|^localhost$", re.I)
SEARCH_URLS = {"youtube": "https://www.youtube.com/results?search_query={q}", "wikipedia": "https://en.wikipedia.org/w/index.php?search={q}",
               "github": "https://github.com/search?q={q}", "amazon": "https://www.amazon.com/s?k={q}",
               "maps": "https://www.google.com/maps/search/{q}", "google maps": "https://www.google.com/maps/search/{q}",
               "reddit": "https://www.reddit.com/search/?q={q}", "stack overflow": "https://stackoverflow.com/search?q={q}"}
FOLDERS = {"download": "Downloads", "downloads": "Downloads", "document": "Documents", "documents": "Documents",
           "picture": "Pictures", "pictures": "Pictures", "photos": "Pictures", "music": "Music", "video": "Videos", "videos": "Videos",
           "desktop": "Desktop", "home": "", "projects": "Documents"}
SCREENSHOT_DIR = Path.home() / "Pictures" / "Screenshots"


@dataclass(frozen=True)
class Result:
    ok: bool
    say: str


def _fail(msg: str) -> Result:
    return Result(False, msg)


SEARCH_ENGINES = {"duckduckgo": "https://duckduckgo.com/?q={q}&ia=web", "brave": "https://search.brave.com/search?q={q}",
                  "startpage": "https://www.startpage.com/do/search?q={q}", "bing": "https://www.bing.com/search?q={q}",
                  "google": "https://www.google.com/search?q={q}"}


def search_url(query: str, env=os.environ) -> str:
    """The results page for `query` on the engine named by NOVA_SEARCH_ENGINE (default DuckDuckGo: no consent wall or robot check for
    an ordinary browser, unlike Google)."""
    template = SEARCH_ENGINES.get(env.get("NOVA_SEARCH_ENGINE", "").strip().lower(), SEARCH_ENGINES["duckduckgo"])
    return template.format(q=quote_plus(query))


class Actions:
    def __init__(self, index: AppIndex, run=subprocess.run, popen=subprocess.Popen, which=shutil.which, clock=time.localtime,
                 proc_root: Path = Path("/proc"), power_root: Path = Path("/sys/class/power_supply"),
                 show_nova=None, hide_nova=None, contacts=None, messenger=None, webapps=None, webapp_host=None, show_panel=None, office=None, memory=None, reminders=None, now=None, screen=None):
        self._screen = screen
        self._office, self._memory, self._reminders, self._now = office, memory, reminders, now
        self._index, self._run, self._popen, self._which = index, run, popen, which
        self._clock, self._proc, self._power = clock, proc_root, power_root
        self._contacts, self._messenger = contacts, messenger
        self._show_panel = show_panel            # shows a page inside the floating conversation window (None when stand-alone)
        self._webapps, self._webapp_host = webapps, webapp_host          # NOVA's Web Apps: the list, and the window that shows them (None when stand-alone)      # None = built lazily (real contacts file / real Teams)
        self._show_nova, self._hide_nova = show_nova, hide_nova    # callbacks into the NOVA window; None when running standalone

    # ---- calendar, mail, tasks, notes, reminders ----
    def _office_call(self, fn):
        from core.mail_oauth import MailError
        if self._office is None:
            return _fail("Calendar and mail only work inside the NOVA app")
        try:
            return Result(True, fn(self._office))
        except MailError as e:
            return _fail(str(e))

    def agenda(self, day: str) -> Result:
        return self._office_call(lambda o: o.agenda(day))

    def unread_mail(self, since: str = "") -> Result:
        return self._office_call(lambda o: o.unread(since))

    def list_tasks(self) -> Result:
        return self._office_call(lambda o: o.tasks())

    def add_task(self, title: str) -> Result:
        return self._office_call(lambda o: o.add_task(title))

    def remember(self, text: str) -> Result:
        if self._memory is None:
            return _fail("Notes only work inside the NOVA app")
        self._memory.remember(text)
        return Result(True, "Okay, I'll remember that")

    def recall(self, query: str) -> Result:
        if self._memory is None:
            return _fail("Notes only work inside the NOVA app")
        hits = self._memory.recall(query)
        if not hits:
            return Result(True, "I couldn't find a note about that")
        top = hits[0]
        return Result(True, f"From your note {top['title'].removeprefix('Voice note: ')}: {top['body'][:240]}" if top["body"] and top["body"] != top["title"].removeprefix("Voice note: ") else top["body"][:240] or top["title"])

    def remind(self, text: str) -> Result:
        from datetime import datetime, timezone
        from assistant.reminders import parse_reminder
        if self._reminders is None:
            return _fail("Reminders only work inside the NOVA app")
        now = (self._now or (lambda: datetime.now(timezone.utc)))()
        parsed = parse_reminder(text, now)
        if parsed is None:
            return _fail("Tell me when and what, like: remind me in ten minutes to call mom")
        due, what = parsed
        self._reminders.add(due, what)
        local = due.astimezone()
        when = local.strftime("%I:%M %p").lstrip("0")
        return Result(True, f"Okay, I'll remind you to {what} at {when}")

    def where_is(self, target: str) -> Result:
        return self._screen.where_is(target) if self._screen is not None else _fail("The screen guide only works inside the NOVA app")

    def read_screen(self) -> Result:
        return self._screen.read_screen() if self._screen is not None else _fail("The screen guide only works inside the NOVA app")

    def due_reminders(self) -> list:
        from datetime import datetime, timezone
        return self._reminders.due((self._now or (lambda: datetime.now(timezone.utc)))()) if self._reminders is not None else []

    # ---- helpers ----
    def _exec(self, *argv) -> subprocess.CompletedProcess | None:
        try:
            return self._run(list(argv), capture_output=True, text=True, timeout=RUN_TIMEOUT_S)
        except (OSError, subprocess.TimeoutExpired):
            return None

    def _ok(self, *argv) -> bool:
        r = self._exec(*argv)
        return r is not None and r.returncode == 0

    def _detach(self, *argv) -> bool:
        try:
            self._popen(list(argv), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                        start_new_session=True)
            return True
        except OSError:
            return False

    # ---- apps and web ----
    def knows_app(self, app: str) -> bool:
        """Is `app` an exact match for an installed program or a well-known website? (Then a quick transcription can be trusted.)"""
        return self._index.match(app)[1] >= 0.9 or site_for(app) is not None        # 0.9 = an exact name or a clear prefix ("teams" for "Teams for Linux")

    def open_webapp(self, app: str) -> Result:
        """Open one of NOVA's Web Apps (Gmail, YouTube, a site you added…) inside NOVA."""
        if self._webapps is None or self._webapp_host is None:
            return _fail("Web Apps only work inside the NOVA app")
        found = self._webapps.find(app)
        if found is None:
            names = ", ".join(a.name for a in self._webapps.list() if a.id != "browser")
            return _fail(f"I don't have a web app called {app}. You have {names}")
        ok = self._webapp_host.request_open(found.id)
        return Result(ok, f"Opening {found.name} in NOVA" if ok else f"I couldn't open {found.name}")

    def add_webapp(self, name: str, url: str) -> Result:
        if self._webapps is None:
            return _fail("Web Apps only work inside the NOVA app")
        from core.webapps import WebAppError
        try:
            created = self._webapps.add(name, url)
        except WebAppError as e:
            return _fail(str(e))
        if self._webapp_host is not None:
            self._webapp_host.request_open(created.id)
        return Result(True, f"Added {created.name} to your web apps and opened it")

    def list_webapps(self) -> Result:
        if self._webapps is None:
            return _fail("Web Apps only work inside the NOVA app")
        names = [a.name for a in self._webapps.list() if a.id != "browser"]
        return Result(True, "Your web apps are " + ", ".join(names) if names else "You have no web apps yet")

    def show_page(self, url: str) -> Result:
        """Show a web page inside the floating conversation window (or NOVA's Browser tab, or Chrome, if that is not available)."""
        from assistant.web import WebError, check_public
        try:
            check_public(url)
        except WebError as e:
            return _fail(str(e))
        if self._show_panel is not None:
            self._show_panel(url)
            return Result(True, "Showing it here")
        if self._webapp_host is None:
            return self.open_url(url)
        ok = self._webapp_host.request_open("browser", url)
        return Result(ok, "Showing it in NOVA's browser" if ok else "I couldn't open the page")

    def compose_email(self, provider: str, to: str, subject: str, body: str) -> Result:
        """Open a new, filled-in e-mail in Gmail or Outlook inside NOVA. Nothing is sent: you read it and press Send."""
        from core.webapps import WebAppError, compose_url
        if self._webapps is None or self._webapp_host is None:
            return _fail("E-mail only works inside the NOVA app")
        try:
            link = compose_url(provider, to, subject, body)
        except WebAppError as e:
            return _fail(str(e))
        app = next((a for a in self._webapps.list() if provider in a.name.lower()), None)
        if app is None:
            return _fail(f"There is no {provider.title()} web app. Add it on the Web Apps page")
        ok = self._webapp_host.request_open(app.id, link)
        who = f" to {to}" if to else ""
        return Result(ok, f"I opened a new {app.name} email{who} for you to review and send" if ok else f"I couldn't open {app.name}")

    def open_app(self, app: str) -> Result:
        head = re.split(r"\s+(?:and|then|and then)\s+|[,.]\s*", app, maxsplit=1)[0].strip()
        if head and head != app and self.knows_app(head):      # "open Teams and message Tarun": open Teams, be honest about the rest
            opened = self.open_app(head)
            return Result(opened.ok, f"{opened.say}. I can only open things, so I left the rest" if opened.ok else opened.say)
        found, score = self._index.match(app)
        webapp = self._webapps.find(app) if self._webapps is not None and self._webapp_host is not None and (found is None or score < 0.9) else None
        if webapp is not None and webapp.id != "browser":          # "open YouTube": the YouTube web app inside NOVA, if you have it
            return self.open_webapp(webapp.name)
        site = site_for(app)
        if site and (found is None or score < 0.9):            # "open YouTube": a website, unless an installed app clearly has that name
            opened = self.open_url(site.url)
            return Result(opened.ok, f"Opening {site.name}" if opened.ok else opened.say)
        if not found:
            return _fail(f"I couldn't find an app called {app}")
        ok = self._launch(found)
        return Result(ok, f"Opening {found.name}" if ok else f"I couldn't start {found.name}")

    def _start(self, *argv, wait: float = LAUNCH_WAIT_S) -> bool:
        """Start a program detached and see whether it dies at once (a launcher that cannot find the app exits with an error within
        milliseconds; a real app keeps running)."""
        try:
            proc = self._popen(list(argv), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        except OSError:
            return False
        waiter = getattr(proc, "wait", None)
        if waiter is None:
            return True
        try:
            return waiter(timeout=wait) == 0
        except subprocess.TimeoutExpired:
            return True                                   # still running: it started

    def _launch(self, app) -> bool:
        """gtk-launch by id, then `gio launch` on the .desktop file, then the file's own Exec line: one of them starts any installed app."""
        gtk = self._which("gtk-launch")
        if gtk and self._start(gtk, app.desktop_id.removesuffix(".desktop")):
            return True
        gio = self._which("gio")
        if gio and app.path and self._start(gio, "launch", app.path):
            return True
        return bool(app.exec_argv) and self._start(*app.exec_argv)

    def close_app(self, app: str) -> Result:
        found = self._index.find(app)
        if not found:
            return _fail(f"I couldn't find an app called {app}")
        ok = self._ok("pkill", "-x", "-U", str(os.getuid()), found.binary[:15])   # comm names are truncated to 15 chars
        return Result(ok, f"Closed {found.name}" if ok else f"{found.name} isn't running")

    def _chrome(self):
        for name in ("google-chrome-stable", "google-chrome", "chromium", "chromium-browser"):
            path = self._which(name)
            if path:
                return path
        return None

    def open_in_browser(self, url: str, new_window: bool = False) -> bool:
        """Open a page in Chrome (a new tab of the window you have open); another browser only if Chrome is not installed."""
        chrome = self._chrome()
        return self._detach(chrome, *(("--new-window",) if new_window else ()), url) if chrome else self._detach("xdg-open", url)

    def open_url(self, url: str) -> Result:
        url = url if "://" in url else f"https://{url}"
        try:
            parts = urlparse(url)
            host, _ = parts.hostname, parts.port
        except ValueError:
            host = None
        if parts.scheme not in ("http", "https") or not host or not _HOST.match(host):
            return _fail("I can only open web addresses")
        ok = self.open_in_browser(url)
        return Result(ok, f"Opening {host}" if ok else "I couldn't open the browser")

    def _show_results(self, panel_url: str, chrome_url: str, label: str) -> Result:
        """Search results appear inside Nova's own conversation window; Chrome only if that window is not available. (The window uses
        DuckDuckGo by default: Google answers an embedded browser with its "unusual traffic" check instead of results.)"""
        if self._show_panel is not None:
            self._show_panel(panel_url)
            return Result(True, f"Here is what I found for {label}")
        ok = self.open_in_browser(chrome_url)
        return Result(ok, f"Searching for {label}" if ok else "I couldn't open the browser")

    def web_search(self, query: str) -> Result:
        url = search_url(query)
        return self._show_results(url, url, query)

    def site_search(self, site: str, query: str) -> Result:
        template = SEARCH_URLS.get(site)
        return self._show_results(*(template.format(q=quote_plus(query)),) * 2, f"{query} on {site}") if template else self.web_search(query)

    def open_tab(self, url: str = "") -> Result:
        """A new tab in Chrome (blank, or on `url`)."""
        if url:
            return self.open_url(url)
        ok = self.open_in_browser("chrome://newtab")
        return Result(ok, "Opened a new tab" if ok else "I couldn't open the browser")

    def play_music(self, query: str, platform: str = "spotify") -> Result:
        """Play a song: the TOP result on Spotify or YouTube Music, opened in Chrome."""
        from assistant.music import music_link
        from assistant.web import WebError
        try:
            link, title, name = music_link(query, platform)
        except WebError as e:
            return _fail(str(e))
        if not self.open_in_browser(link):
            return _fail("I couldn't open the browser")
        return Result(True, f"Playing {title.split(' - ')[0] if title and platform == 'youtube music' else query} on {name}" if title else f"Opened {query} on {name}")

    def open_top_result(self, query: str) -> Result:
        """Search the web and open the first result in Chrome (the way you would click the top link)."""
        from assistant.web import WebError, search_web
        try:
            hits = search_web(query, limit=3)
        except WebError as e:
            return _fail(str(e))
        top = hits[0]
        if not self.open_in_browser(top["url"]):
            return _fail("I couldn't open the browser")
        return Result(True, f"Opened {top['title'][:70]}")

    def find_contact(self, spoken: str):
        if self._contacts is None:
            from assistant.contacts import Contacts
            self._contacts = Contacts()
        return self._contacts.find(spoken)

    def send_message(self, name: str, email: str, body: str) -> Result:
        if self._messenger is None:
            from assistant.messenger import Messenger
            self._messenger = Messenger()
        sent = self._messenger.send_teams(name, email, body)
        return Result(sent.ok, sent.say)

    def show_nova(self) -> Result:
        if not self._show_nova:
            return _fail("The NOVA app isn't running. Start it with start dot s h")
        self._show_nova()
        return Result(True, "Opening NOVA")

    def hide_nova(self) -> Result:
        if not self._hide_nova:
            return _fail("The NOVA app isn't running")
        self._hide_nova()
        return Result(True, "NOVA is in the tray")

    def open_folder(self, folder: str) -> Result:
        name = FOLDERS.get(folder.rstrip("s") if folder.rstrip("s") in ("download", "document", "picture", "video") else folder, folder)
        path = Path.home() if name == "" else Path.home() / name
        if not path.is_dir():
            return _fail(f"I can't find your {folder} folder")
        ok = self._detach("xdg-open", str(path))
        return Result(ok, f"Opening {folder}" if ok else "I couldn't open the file manager")

    def calculate(self, answer: str, spoken: str) -> Result:
        return Result(True, f"That's {answer}")

    def ip_address(self) -> Result:
        r = self._exec("ip", "-4", "route", "get", "1.1.1.1")
        m = re.search(r"\bsrc (\d+\.\d+\.\d+\.\d+)", r.stdout if r and r.returncode == 0 else "")
        return Result(True, f"Your local address is {m.group(1).replace('.', ' dot ')}") if m else _fail("You don't seem to be online")

    # ---- audio and media ----
    def volume_set(self, percent: int) -> Result:
        level = max(0, min(100, int(percent))) / 100
        ok = self._ok("wpctl", "set-volume", "-l", str(MAX_VOLUME), SINK, f"{level:.2f}")
        return Result(ok, f"Volume {int(level * 100)} percent" if ok else "I couldn't change the volume")

    def volume_change(self, delta: int) -> Result:
        step = f"{abs(int(delta))}%{'+' if delta > 0 else '-'}"
        ok = self._ok("wpctl", "set-volume", "-l", str(MAX_VOLUME), SINK, step)
        return Result(ok, "Volume up" if ok and delta > 0 else "Volume down" if ok else "I couldn't change the volume")

    def volume_mute(self) -> Result:
        return Result(self._ok("wpctl", "set-mute", SINK, "1"), "Muted")

    def volume_unmute(self) -> Result:
        return Result(self._ok("wpctl", "set-mute", SINK, "0"), "Unmuted")

    def _player_call(self, method: str, done: str) -> Result:
        listing = self._exec("qdbus6")
        names = [n.strip() for n in (listing.stdout.splitlines() if listing and listing.returncode == 0 else [])
                 if n.strip().startswith("org.mpris.MediaPlayer2.")]
        if not names:
            return _fail("No media player is running")
        ok = self._ok("qdbus6", names[0], "/org/mpris/MediaPlayer2", f"org.mpris.MediaPlayer2.Player.{method}")
        return Result(ok, done if ok else "The player didn't respond")

    def media_toggle(self) -> Result: return self._player_call("PlayPause", "Done")
    def media_next(self) -> Result: return self._player_call("Next", "Next track")
    def media_previous(self) -> Result: return self._player_call("Previous", "Previous track")

    # ---- session and power (polkit decides; never sudo) ----
    def _power_cmd(self, argv: list, doing: str, failed: str) -> Result:
        """Run a power command and report what REALLY happened: "Shutting down" is only said when the system accepted the request."""
        r = self._exec(*argv)
        if r is not None and r.returncode == 0:
            return Result(True, doing)
        why = " ".join(((r.stderr or r.stdout or "") if r is not None else "").split())[:120]
        return Result(False, f"I couldn't {failed}" + (f": {why}" if why else ""))

    def lock(self) -> Result: return Result(self._ok("loginctl", "lock-session"), "Locking the screen")
    def suspend(self) -> Result: return self._power_cmd(["systemctl", "suspend"], "Going to sleep", "put the computer to sleep")
    def hibernate(self) -> Result: return self._power_cmd(["systemctl", "hibernate"], "Hibernating", "hibernate")
    def reboot(self) -> Result: return self._power_cmd(["systemctl", "reboot"], "Restarting", "restart")
    def shutdown(self) -> Result: return self._power_cmd(["systemctl", "poweroff"], "Shutting down", "shut down")
    def logout(self) -> Result: return self._power_cmd(["qdbus6", "org.kde.Shutdown", "/Shutdown", "org.kde.Shutdown.logout"], "Logging out", "log out")

    def wifi(self, on: bool) -> Result:
        ok = self._ok("nmcli", "radio", "wifi", "on" if on else "off")
        return Result(ok, f"Wi-Fi {'on' if on else 'off'}" if ok else "I couldn't change Wi-Fi")

    def screenshot(self, mode: str = "full") -> Result:
        """Save a screenshot in ~/Pictures/Screenshots. mode: full, region (you drag a box), window (the active window) or screen (the monitor under the pointer)."""
        flags = {"full": "--fullscreen", "region": "--region", "window": "--activewindow", "screen": "--current"}
        flag = flags.get(mode)
        if flag is None:
            return _fail(f"I can't take a {mode} screenshot")
        SCREENSHOT_DIR.mkdir(parents=True, exist_ok=True)
        path = SCREENSHOT_DIR / time.strftime("NOVA %Y-%m-%d %H.%M.%S.png", self._clock())
        ok = self._ok("spectacle", "--background", "--nonotify", flag, "--output", str(path))
        if not ok:
            return _fail("I couldn't take a screenshot")
        return Result(True, "Screenshot saved in your Pictures Screenshots folder" if mode == "full" else f"{mode.title()} screenshot saved")

    def latest_screenshot(self):
        shots = [f for f in SCREENSHOT_DIR.glob("*") if f.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp")] if SCREENSHOT_DIR.is_dir() else []
        return max(shots, key=lambda f: f.stat().st_mtime, default=None)

    def open_screenshot(self, which: str = "last") -> Result:
        """Open the newest screenshot in the default image viewer, or (which="folder") the screenshots folder."""
        if which == "folder":
            SCREENSHOT_DIR.mkdir(parents=True, exist_ok=True)
            ok = self._detach("xdg-open", str(SCREENSHOT_DIR))
            return Result(ok, "Opening your screenshots folder" if ok else "I couldn't open the screenshots folder")
        shot = self.latest_screenshot()
        if shot is None:
            return _fail("You don't have any screenshots yet")
        ok = self._detach("xdg-open", str(shot))
        return Result(ok, "Opening your latest screenshot" if ok else "I couldn't open the screenshot")

    # ---- information ----
    def time(self) -> Result: return Result(True, "It's " + time.strftime("%-I:%M %p", self._clock()))
    def date(self) -> Result: return Result(True, "Today is " + time.strftime("%A, %-d %B %Y", self._clock()))

    def battery(self) -> Result:
        for bat in sorted(self._power.glob("BAT*")):
            try:
                pct = (bat / "capacity").read_text().strip()
                state = (bat / "status").read_text().strip().lower()
            except OSError:
                continue
            return Result(True, f"Battery is at {pct} percent and {state}")
        return _fail("This computer has no battery")

    def system_status(self) -> Result:
        try:
            meminfo = {k: int(v.split()[0]) for k, v in (l.split(":", 1) for l in (self._proc / "meminfo").read_text().splitlines())}
            load = (self._proc / "loadavg").read_text().split()[0]
        except (OSError, ValueError):
            return _fail("I couldn't read the system status")
        used = 100 - round(100 * meminfo["MemAvailable"] / meminfo["MemTotal"])
        disk = shutil.disk_usage(Path.home())
        return Result(True, f"Memory {used} percent used, load {load}, disk {round(100 * disk.used / disk.total)} percent full")
