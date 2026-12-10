"""Everything Nova can DO, as named tools with typed arguments — used both by the fast rule-based path and by the AI agent (assistant.agent).

Each tool has a risk level:
  read     looks only (open windows, disk space, biggest files…)                     — runs at once
  act      does something small and reversible (open an app, change the volume…)      — runs at once
  confirm  changes things (run a command, move files to the Trash, clear caches)      — Nova reads it back and waits for a spoken "yes"
File tools are built on core.storage_files.FileAccess, so they keep its rules: only your home folder and data drives, symlinks never
followed, keys / passwords / NOVA's own data never touched. Commands are run WITHOUT a shell and never with sudo."""
import os
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

from core.storage import human, mounted_drives, status as storage_status
from core.storage_files import SKIPPED_DIRS, FileAccess, FileAccessError
from assistant.sections import NOT_HERE, SECTION_NAMES, SECTION_TOOLS
from assistant.toolkit import REQUIRED, Tool, ToolResult, _t
from core.system import CommandError, safe_argv

MAX_ARG_CHARS = 300
MAX_BODY_CHARS = 6000              # an e-mail or message body: a drafted 200-word mail is ~1,300 characters
MAX_TEXT = 600
RUN_TIMEOUT_S = 30
ADMIN_TIMEOUT_S = 180             # the system's password window is open while this runs
MAX_FILE_BYTES, MAX_WRITE_CHARS = 200_000, 100_000
# What may be run with administrator rights (through the system's own password prompt). Package managers, services, logs and disk tools: the
# usual "manage the system" jobs; nothing that deletes or rewrites arbitrary files.
ADMIN_COMMANDS = frozenset({"zypper", "apt", "apt-get", "dnf", "yum", "pacman", "flatpak", "snap", "systemctl", "journalctl", "snapper", "timeshift", "fstrim",
                            "hostnamectl", "timedatectl", "localectl", "nmcli", "ufw", "firewall-cmd", "btrfs", "smartctl", "lsblk", "df", "du", "ls", "stat",
                            "free", "uptime", "dmesg", "lsmod", "ss", "ip"})           # no cat/grep/find/mount: reading arbitrary files as root is how secrets leak
ADMIN_SYSTEMCTL_BLOCKED = frozenset({"poweroff", "reboot", "halt", "suspend", "hibernate", "hybrid-sleep", "kexec", "rescue", "emergency", "isolate", "default"})
SECRET_NAMES = frozenset({".env", "id_rsa", "id_ed25519", "id_ecdsa", ".netrc", ".pgpass", "credentials", "secrets", ".npmrc", ".git-credentials", "kdewallet.kwl"})
SECRET_SUFFIXES = (".pem", ".key", ".p12", ".pfx", ".kdbx", ".gpg", ".asc")
FIND_BUDGET_S, FIND_LIMIT = 6.0, 12
DENIED_COMMANDS = frozenset({"mkfs", "dd", "shred", "fdisk", "parted", "wipefs", "shutdown", "reboot", "poweroff", "halt", "init", "passwd",
                             "visudo", "chpasswd", "userdel", "usermod", "crontab", "systemctl", "kill", "killall", "pkill"})
PATH_COMMANDS = frozenset({"rm", "rmdir", "mv", "chmod", "chown", "truncate", "cp"})
CLEAN_UP = {"trash": "Trash", "user_cache": "user caches", "dev_cache": "developer caches"}


# Labels a spoken "click" will never press: a misheard word must not delete, pay, send, grant or sign anything. Matched on word STEMS (deleting, sent, payment) after
# Unicode normalisation, against what was asked for AND what the screen reader actually matched.
DANGEROUS_CLICK = re.compile(r"\b(?:delet|remov|eras|wip|format|uninstall|empt|purg|reset|pay|buy|bought|purchas|checkout|order|send|sent|submit|confirm|sign|log ?out|"
                             r"shut ?down|power|restart|reboot|allow|grant|authori[sz]|accept|agree|install|discard|overwrit|replac|trash|unsubscrib|subscrib|disable|"
                             r"disconnect|unlink|publish|post|transfer|withdraw|donat|kill|quit|clear|apply|block)\w*", re.I)
RING_DELAY_S = 0.35                                 # the ring shows first, so you can see where the click is going


def is_dangerous_click(label: str) -> bool:
    import unicodedata
    return bool(DANGEROUS_CLICK.search(unicodedata.normalize("NFKC", label or "").casefold()))


TOOLS = [
    # --- look ---
    _t("list_windows", "the apps and windows that are open right now, and which one is active", "read"),
    _t("disk_usage", "how full each drive is and how much space is free", "read"),
    _t("biggest_files", "the largest files in a folder (default: the home folder)", "read", folder=(str, ""), min_mb=(int, 100)),
    _t("folder_sizes", "what is taking space inside one folder, biggest first (default: the home folder)", "read", folder=(str, "")),
    _t("find_files", "files in the home folder whose name contains some text", "read", name=str, folder=(str, "")),
    _t("top_processes", "the programs using the most CPU and memory right now", "read"),
    _t("system_status", "memory, load and disk use in one line", "read"),
    _t("battery", "battery level and charging state", "read"),
    _t("time", "the current time", "read"), _t("date", "today's date", "read"), _t("ip_address", "this computer's local address", "read"),
    # --- small, reversible actions ---
    _t("list_webapps", "the websites set up as apps inside NOVA (Gmail, Outlook, YouTube…)", "read"),
    _t("search_web", "search the internet and get the top results (title, address, snippet)", "read", query=str),
    _t("read_page", "read a web page's text (an article, documentation) from its https address", "read", url=str),
    _t("project_info", "understand a software project on this computer: what it is (README), its languages, top-level layout and git state. folder is a path under the home "
       "folder or just the project's name (searched in Documents); leave it empty for the project NOVA itself runs from", "read", folder=(str, "")),
    _t("find_apps", "installed apps matching a name or a purpose (\"video editor\", \"pdf\", \"chat\"): use it when you are not sure which app to open", "read", query=str),
    _t("open_app", "open an installed app (or a well-known website such as YouTube or Gmail) by name; if it is already open it is brought to the front", "act", app=str),
    _t("switch_to", "bring an app that is already open to the front; opens it if it is not open", "act", app=str),
    _t("open_webapp", "open one of NOVA's web apps (Gmail, Outlook, YouTube, Instagram, or one the user added) inside NOVA", "act", app=str),
    _t("play_music", "play a song or artist: opens the TOP result on Spotify (default) or YouTube Music in Chrome. platform: spotify or youtube music. "
       "Music is ALWAYS played on one of these two", "act", query=str, platform=(str, "spotify")),
    _t("open_top_result", "search the web and open the first result in Chrome, like clicking the top link", "act", query=str),
    _t("open_tab", "open a new Chrome tab, on a web address if one is given", "act", url=(str, "")),
    _t("add_webapp", "add a website as a web app inside NOVA, and open it", "act", name=str, url=str),
    _t("show_page", "show a web page inside the floating conversation window, so the user sees it right there (use it after finding a page they want to see; "
       "search results are shown there automatically)", "act", url=str),
    _t("compose_email", "open a NEW, filled-in e-mail in Gmail or Outlook inside NOVA for the user to review and send (provider: gmail or outlook; to may be empty)", "act",
       provider=str, to=(str, ""), subject=(str, ""), body=(str, "")),
    _t("open_url", "open a web address in the user's own browser", "act", url=str),
    _t("web_search", "search Google", "act", query=str),
    _t("site_search", "search a site (youtube, wikipedia, github, amazon, maps, reddit, stack overflow)", "act", site=str, query=str),
    _t("open_folder", "open a folder in the file manager: downloads, documents, pictures, music, videos, desktop, home", "act", folder=str),
    _t("phone_status", "is the user's phone connected through KDE Connect, and its battery level", "read"),
    _t("phone_ring", "make the user's phone ring so they can find it", "act"),
    _t("phone_send_text", "send a piece of text (or a link) to the user's phone", "act", text=str),
    _t("phone_send_file", "send one file from the home folder to the user's phone", "act", path=str),
    _t("phone_sms", "send a text message (SMS) from the user's phone to a phone number", "confirm", to=str, message=str),
    _t("open_path", "open a file or folder from the home folder with its default app", "act", path=str),
    _t("volume_set", "set the volume, 0-100", "act", percent=int), _t("volume_change", "turn the volume up or down by delta (-50..50)", "act", delta=int),
    _t("volume_mute", "mute", "act"), _t("volume_unmute", "unmute", "act"),
    _t("media_toggle", "play or pause music/video", "act"), _t("media_next", "next track", "act"), _t("media_previous", "previous track", "act"),
    _t("lock", "lock the screen", "act"), _t("screenshot", "take a screenshot, saved in ~/Pictures/Screenshots. mode: full (default), region (user drags a box), window (active window) or screen (current monitor)", "act", mode=(str, "full")),
    _t("open_screenshot", "open the newest screenshot (which=last, default) or the screenshots folder (which=folder). Use it for \"open the screenshot you just saved\"", "act", which=(str, "last")),
    _t("show_nova", "open the NOVA app window", "act"), _t("hide_nova", "hide the NOVA app window to the tray", "act"),
    # --- changes: always confirmed aloud first ---
    _t("read_file", "read a text file from the home folder (up to ~100 KB). Use it before editing a file", "read", path=str),
    _t("run_command", "run ONE command (no pipes, redirects or sudo) in the home folder and report what it printed. admin=true runs it as administrator through the "
       "system's password window (package managers, services, logs, disks only); terminal=true runs it in a visible Konsole window instead", "confirm",
       command=str, admin=(bool, False), terminal=(bool, False)),
    _t("type_text", "type text with the keyboard into an app, as if the user typed it. app (optional) is opened/brought to the front first; enter=true presses Enter after. "
       "Use it for typing into any app or into a terminal window; needs the user's one-time keyboard permission", "confirm", text=str, enter=(bool, False), app=(str, "")),
    _t("click_on", "click a button, link, menu or any text that is visible on the screen, by its label (it finds the words, circles them, then clicks with the mouse). "
       "It will not click delete, pay, send, log out and similar labels", "act", target=str),
    _t("press_keys", "press a key or combination in the active app, e.g. enter, ctrl+t, ctrl+shift+n, alt+left", "confirm", keys=str),
    _t("write_file", "create or overwrite a text file in the home folder with the given content (the old version is kept as name~)", "confirm", path=str, content=str),
    _t("append_file", "add text to the end of a file in the home folder (created if missing)", "confirm", path=str, content=str),
    _t("replace_in_file", "change text inside a file in the home folder: replaces ONE exact occurrence of old with new (old must be unique; the old version is kept as name~)",
       "confirm", path=str, old=str, new=str),
    _t("trash_files", "move one file or folder from the home folder to the Trash (recoverable)", "confirm", path=str),
    _t("clean_up", "empty the Trash (trash), clear user caches (user_cache) or developer caches (dev_cache)", "confirm", what=str),
    # --- NOVA's own sections (notes, projects, docker, workflows, meeting, music, storage, settings, calendar tasks, navigation): assistant/sections/ ---
    *SECTION_TOOLS,
]
_BY_NAME = {t.name: t for t in TOOLS}
_LOOSE_NAMES = {re.sub(r"[^a-z0-9]", "", t.name): t.name for t in TOOLS}


def canonical_tool_name(name) -> str:
    """The real tool a model's spelling points at: "presskeys", "Press-Keys" and "pressKeys" all mean press_keys. Unknown names come back unchanged."""
    if name in _BY_NAME:
        return name
    return _LOOSE_NAMES.get(re.sub(r"[^a-z0-9]", "", str(name).lower()), name)
ACTION_ARGS = {"play_music": ("query", "platform"), "open_top_result": ("query",), "open_tab": ("url",), "open_webapp": ("app",), "add_webapp": ("name", "url"), "show_page": ("url",), "compose_email": ("provider", "to", "subject", "body"), "open_app": ("app",), "open_url": ("url",), "web_search": ("query",), "site_search": ("site", "query"), "open_folder": ("folder",),
               "volume_set": ("percent",), "volume_change": ("delta",), "screenshot": ("mode",), "open_screenshot": ("which",)}


def _short(text: str, limit: int = MAX_TEXT) -> str:
    text = " ".join(text.split())
    return text if len(text) <= limit else text[:limit].rsplit(" ", 1)[0] + "…"


class Toolbox:
    def __init__(self, actions, windows=None, files=None, cleaner=None, drives=storage_status, run=subprocess.run, home=None, clock=time.monotonic, keyboard=None, sleep=time.sleep, screen_info=None, phones=None, sections=None):
        self.observer = None                                    # assistant.trace.Trace: told about every tool that runs, so the page can show the steps
        self._sections = sections                               # assistant.sections.Sections: NOVA's own notes, docker, meeting…; None outside the NOVA app
        self._phones = phones                                   # assistant.phone.Phones (KDE Connect); made on first use
        self._actions, self._windows, self._files, self._cleaner = actions, windows, files, cleaner
        self._drives, self._run, self._clock = drives, run, clock
        self._keyboard, self._sleep, self._screen_info = keyboard, sleep, screen_info
        self._home = Path(os.path.realpath(home or Path.home()))

    # ---- catalogue ----
    def has(self, name: str) -> bool:
        return name in _BY_NAME

    def risk(self, name: str) -> str:
        return _BY_NAME[name].risk

    def catalogue(self) -> str:
        """One line per tool for the AI's instructions: name(args) — what it does [needs confirmation]."""
        lines = []
        for t in TOOLS:
            args = ", ".join(f"{k}" + ("" if d is REQUIRED else "?") for k, (_, d) in t.params.items())
            lines.append(f"- {t.name}({args}): {t.doc}" + (" [the user must confirm]" if t.risk == "confirm" else ""))
        return "\n".join(lines)

    def prepare(self, name: str, args) -> dict:
        """Validated, typed arguments with defaults filled in. ValueError (safe to show the AI) on anything wrong."""
        tool = _BY_NAME.get(name)
        if tool is None:
            raise ValueError(f"there is no tool called {name}")
        if not isinstance(args, dict) or set(args) - set(tool.params):
            raise ValueError(f"{name} takes: {', '.join(tool.params) or 'no arguments'}")
        out = {}
        for key, (kind, default) in tool.params.items():
            if key not in args:
                if default is REQUIRED:
                    raise ValueError(f"{name} needs {key}")
                out[key] = default
                continue
            value = args[key]
            if kind is bool:
                if isinstance(value, bool):
                    out[key] = value
                elif isinstance(value, str) and value.strip().lower() in ("true", "false"):
                    out[key] = value if key in ("content", "old", "new") else value.strip()      # file text keeps its exact spaces and newlines.lower() == "true"
                else:
                    raise ValueError(f"{key} must be true or false")
                continue
            if kind is int:
                if isinstance(value, bool) or not isinstance(value, (int, float, str)):
                    raise ValueError(f"{key} must be a number")
                try:
                    out[key] = int(float(value))
                except ValueError:
                    raise ValueError(f"{key} must be a number") from None
            else:
                limit = MAX_WRITE_CHARS if key in ("content", "old", "new") else MAX_BODY_CHARS if key == "body" else MAX_ARG_CHARS
                if not isinstance(value, str) or len(value) > limit or "\0" in value or (default is REQUIRED and key not in ("new", "content") and not value.strip()):
                    raise ValueError(f"{key} must be non-empty text")
                out[key] = value if key in ("content", "old", "new") else value.strip()      # file text keeps its exact spaces and newlines
        return out

    def asks_first(self, name: str, args: dict) -> bool:
        """Must the user say yes before this exact call runs, even when they asked for it themselves? (Deleting, stopping, restarting, running a workflow, adding
        a calendar event: anything NOVA's own sections do that is hard to undo or seen by others.)"""
        return name in SECTION_NAMES and self._sections is not None and self._sections.asks_first(name, args)

    def preflight(self, name: str, args: dict):
        """Before a yes is asked for: None when the call can go ahead, else the ToolResult to give instead (locked, not found, "which one?")."""
        if name not in SECTION_NAMES:
            return None
        return ToolResult(False, NOT_HERE) if self._sections is None else self._sections.preflight(name, args)

    def describe(self, name: str, args: dict) -> str:
        """The question read back before a risky tool runs."""
        if name in SECTION_NAMES and self._sections is not None:
            return self._sections.describe(name, args)
        if name == "run_command":
            how = " as administrator" if args.get("admin") else ""
            return f"Run the command{how}: {args['command']}?"
        if name in ("write_file", "append_file", "replace_in_file"):
            return f"Change {os.path.basename(args['path'].rstrip('/')) or args['path']}?"
        if name == "trash_files":
            return f"Move {os.path.basename(args['path'].rstrip('/')) or args['path']} to the Trash?"
        if name == "clean_up":
            return f"Clear the {CLEAN_UP.get(args['what'], args['what'])}?"
        return f"Do {name}?"

    # ---- running ----
    def call(self, name: str, args) -> ToolResult:
        trace = self.observer
        step = trace.begin(name, args if isinstance(args, dict) else {}) if trace is not None else None
        result = self._call(name, args)
        if trace is not None:
            trace.finish(step, result.ok, result.text)
        return result

    def _call(self, name: str, args) -> ToolResult:
        try:
            clean = self.prepare(name, args)
            if name in SECTION_NAMES:
                return ToolResult(False, NOT_HERE) if self._sections is None else self._sections.call(name, clean)
            return getattr(self, f"_do_{name}")(**clean) if hasattr(self, f"_do_{name}") else self._delegate(name, clean)
        except ValueError as e:
            return ToolResult(False, str(e))
        except FileAccessError as e:
            return ToolResult(False, str(e))
        except (OSError, subprocess.SubprocessError):
            return ToolResult(False, f"{name} failed")

    def _delegate(self, name: str, args: dict) -> ToolResult:
        method = getattr(self._actions, name)
        r = method(*(args[k] for k in ACTION_ARGS.get(name, ())))
        return ToolResult(r.ok, r.say)

    # ---- looking ----
    def _do_list_windows(self) -> ToolResult:
        wins = self._windows.list_windows() if self._windows else []
        if not wins:
            return ToolResult(False, "I couldn't see any open windows")
        lines = [f"{'ACTIVE ' if w.active else ''}{w.app}: {w.title[:70]}" for w in wins[:12]]
        summary = self._windows.describe(wins)
        return ToolResult(True, summary + ". Windows: " + "; ".join(lines), spoken=summary)

    def _do_disk_usage(self) -> ToolResult:
        try:
            drives = self._drives()["drives"]
        except (OSError, KeyError):
            return ToolResult(False, "I couldn't read the disks")
        if not drives:
            return ToolResult(False, "I found no drives")
        return ToolResult(True, ". ".join(f"{d['mount']} is {d['percent']} percent full, {human(d['free'])} free of {human(d['total'])}" for d in drives[:4]))

    def _do_biggest_files(self, folder: str, min_mb: int) -> ToolResult:
        found = self._fileaccess().largest(folder or None, min_mb=max(1, min(min_mb, 100000)), limit=8, budget_s=15.0)
        if not found["files"]:
            return ToolResult(True, f"No files bigger than {min_mb} megabytes in {found['path']}")
        rows = ", ".join(f"{os.path.basename(f['path'])} {human(f['size'])} in {os.path.dirname(f['path'])}" for f in found["files"])
        top = ", ".join(f"{os.path.basename(f['path'])}, {human(f['size'])}" for f in found["files"][:3])
        return ToolResult(True, _short(("Search was cut short. " if not found["complete"] else "") + "Largest files: " + rows), spoken=f"The biggest files are {top}")

    def _do_folder_sizes(self, folder: str) -> ToolResult:
        b = self._fileaccess().browse(folder or None)
        rows = ", ".join(f"{e['name']} {human(e['size'])}" for e in b["entries"][:8])
        top = ", ".join(f"{e['name']}, {human(e['size'])}" for e in b["entries"][:3])
        return ToolResult(True, _short(f"{b['path']} is {human(b['total'])} in total. Biggest: {rows}"), spoken=f"{os.path.basename(b['path']) or 'It'} is {human(b['total'])}. The biggest are {top}")

    def _do_find_files(self, name: str, folder: str) -> ToolResult:
        root = self._fileaccess().resolve(folder or str(self._home))
        needle, start, hits = name.lower(), self._clock(), []
        for here, dirs, files in os.walk(root, followlinks=False):
            if self._clock() - start > FIND_BUDGET_S or len(hits) >= FIND_LIMIT:
                break
            dirs[:] = [d for d in dirs if not d.startswith(".") and d not in SKIPPED_DIRS and d not in ("node_modules", "__pycache__")]
            hits += [os.path.join(here, f) for f in files if needle in f.lower() and not f.startswith(".")]
        if not hits:
            return ToolResult(True, f"I found no file with {name} in its name")
        return ToolResult(True, _short(f"Found {len(hits[:FIND_LIMIT])}: " + "; ".join(h.replace(str(self._home), "~") for h in hits[:FIND_LIMIT])))

    def _do_top_processes(self) -> ToolResult:
        r = self._run(["ps", "-eo", "comm=,pcpu=,pmem=", "--sort=-pcpu"], capture_output=True, text=True, timeout=5)
        rows = [l.split() for l in r.stdout.splitlines()[:8] if len(l.split()) >= 3]
        if not rows:
            return ToolResult(False, "I couldn't read the processes")
        top = ", ".join(f"{a[0]} at {a[1]} percent" for a in rows[:3])
        return ToolResult(True, "Busiest right now: " + ", ".join(f"{a[0]} {a[1]} percent CPU, {a[2]} percent memory" for a in rows), spoken=f"The busiest programs are {top}")

    def _fileaccess(self):
        if self._files is None:
            self._files = FileAccess(home=self._home)
        return self._files

    def _project_dir(self, folder: str):
        if not folder.strip():
            return Path(__file__).resolve().parent.parent
        raw = Path(os.path.expanduser(folder))
        if raw.is_absolute():
            cands = [raw]
        else:
            roots = [self._home, self._home / "Documents", self._home / "Documents" / "SSA_PROJECTS", self._home / "Documents" / "SSA_PROJECTS" / "My work"]
            cands = [r / raw for r in roots]
            wanted = re.sub(r"[^a-z0-9]", "", folder.lower())
            for r in roots:
                if r.is_dir():
                    cands += [d for d in sorted(r.iterdir()) if d.is_dir() and re.sub(r"[^a-z0-9]", "", d.name.lower()) == wanted]
        for c in cands:
            real = Path(os.path.realpath(c))
            if real.is_dir() and (real == self._home or self._home in real.parents):
                return real
        return None

    def _do_project_info(self, folder: str) -> ToolResult:
        root = self._project_dir(folder)
        if root is None:
            return ToolResult(False, f"I couldn't find a project called {folder}")
        entries = sorted(e for e in root.iterdir() if not e.name.startswith(".") and e.name not in SKIPPED_DIRS and e.name != "__pycache__")
        dirs = [e.name for e in entries if e.is_dir()][:15]
        exts: dict = {}
        for e in list(root.rglob("*"))[:3000]:
            if e.is_file() and not any(part in SKIPPED_DIRS or part.startswith(".") for part in e.relative_to(root).parts) and e.suffix:
                exts[e.suffix] = exts.get(e.suffix, 0) + 1
        langs = ", ".join(f"{k} x{v}" for k, v in sorted(exts.items(), key=lambda kv: -kv[1])[:5])
        readme = next((root / n for n in ("README.md", "README.rst", "README.txt", "README") if (root / n).is_file()), None)
        about = ""
        if readme is not None:
            about = _short(" ".join(readme.read_text(encoding="utf-8", errors="replace").split()), 350)
        git = ""
        if (root / ".git").exists() and shutil.which("git"):
            r = self._run(["git", "-C", str(root), "status", "--short", "--branch"], capture_output=True, text=True, timeout=5)
            lines = (r.stdout or "").splitlines()
            git = f" Git: {lines[0].lstrip('# ')}, {max(0, len(lines) - 1)} changed files." if lines else ""
        text = f"{root.name} at {root}. Folders: {', '.join(dirs) or 'none'}. Main file types: {langs or 'none'}.{git} README: {about or 'none'}"
        return ToolResult(True, _short(text, 900), spoken=f"{root.name}: {about[:160] or 'a project with ' + langs}")

    def _do_find_apps(self, query: str) -> ToolResult:
        index = getattr(self._actions, "_index", None)
        found = index.search(query, limit=5) if index is not None else []
        if not found:
            return ToolResult(True, f"No installed app matches {query}")
        return ToolResult(True, "Matching apps: " + ", ".join(a.name for a in found), spoken="I found " + ", ".join(a.name for a in found[:3]))

    def _do_search_web(self, query: str) -> ToolResult:
        from assistant.web import WebError, search_web
        try:
            hits = search_web(query)
        except WebError as e:
            return ToolResult(False, str(e))
        lines = [f"{i}. {h['title']} — {h['url']} — {h['snippet'][:160]}" for i, h in enumerate(hits[:5], 1)]
        return ToolResult(True, _short("Top results: " + " | ".join(lines), 1400), spoken=f"The top result is {hits[0]['title']}")

    def _do_read_page(self, url: str) -> ToolResult:
        from assistant.web import WebError, read_page
        try:
            title, text = read_page(url)
        except WebError as e:
            return ToolResult(False, str(e))
        return ToolResult(True, f"Page: {title}. Text: {text[:3500]}", spoken=f"I read {title or 'the page'}")

    # ---- small actions with logic of their own ----
    def _do_open_app(self, app: str) -> ToolResult:
        """An app that is already open is brought to the front instead of being launched a second time."""
        if self._windows:
            win = self._windows.find(app)
            if win is not None and win.app.lower() == (self._actions._index.find(app).name.lower() if getattr(self._actions, "_index", None) and self._actions._index.find(app) else win.app.lower()):
                if self._windows.focus(win):
                    return ToolResult(True, f"{win.app} was already open, so I switched to it")
        return self._delegate("open_app", {"app": app})

    def _do_switch_to(self, app: str) -> ToolResult:
        if self._windows:
            win = self._windows.find(app)
            if win is not None and self._windows.focus(win):
                return ToolResult(True, f"Switched to {win.app}")
        return self._delegate("open_app", {"app": app})

    def _phone(self, action) -> ToolResult:
        from assistant.phone import PhoneError, Phones
        try:
            return ToolResult(True, action(self._phones or Phones()))
        except PhoneError as e:
            return ToolResult(False, str(e))

    def _do_phone_status(self) -> ToolResult:
        return self._phone(lambda p: p.status())

    def _do_phone_ring(self) -> ToolResult:
        return self._phone(lambda p: p.ring())

    def _do_phone_send_text(self, text: str) -> ToolResult:
        return self._phone(lambda p: p.send_text(text))

    def _do_phone_send_file(self, path: str) -> ToolResult:
        target = self._fileaccess().resolve(path)               # only the home folder and data drives, never keys or passwords
        if not target.is_file() or target.name in SECRET_NAMES or target.suffix in SECRET_SUFFIXES:
            return ToolResult(False, "I can only send an ordinary file from your home folder")
        return self._phone(lambda p: p.send_file(str(target)))

    def _do_phone_sms(self, to: str, message: str) -> ToolResult:
        return self._phone(lambda p: p.sms(to, message))

    def _do_open_path(self, path: str) -> ToolResult:
        target = self._fileaccess().resolve(path)
        if not target.exists():
            return ToolResult(False, "That doesn't exist")
        ok = self._actions._detach("xdg-open", str(target))
        return ToolResult(ok, f"Opening {target.name}" if ok else "I couldn't open it")

    # ---- changes (already confirmed aloud by the caller) ----
    def _do_run_command(self, command: str, admin: bool = False, terminal: bool = False) -> ToolResult:
        try:
            argv = safe_argv(command)
        except CommandError as e:
            return ToolResult(False, str(e))
        if any(a in ("|", "||", "&&", ";", ">", ">>", "<", "&") or a.endswith(";") for a in argv):
            return ToolResult(False, "I can run one command at a time, without pipes or redirects")
        argv = [os.path.expanduser(a) if a.startswith("~") else a for a in argv]      # no shell, so "~" has to be expanded here
        refusal = self._refuse_admin(argv) if admin else self._refuse(argv)
        if refusal:
            return ToolResult(False, refusal)
        full = ["pkexec", *argv] if admin else argv
        if terminal:
            return self._in_konsole(full, argv)
        try:
            r = self._run(full, capture_output=True, text=True, timeout=ADMIN_TIMEOUT_S if admin else RUN_TIMEOUT_S, cwd=str(self._home), stdin=subprocess.DEVNULL)
        except subprocess.TimeoutExpired:
            return ToolResult(False, f"It was still running after {ADMIN_TIMEOUT_S if admin else RUN_TIMEOUT_S} seconds, so I stopped it")
        except FileNotFoundError:
            return ToolResult(False, "Administrator rights are not available on this computer (pkexec is missing)" if admin else f"There is no program called {argv[0]}")
        if admin and r.returncode in (126, 127):
            return ToolResult(False, "Administrator approval was not given, so I did not run it")
        out = _short((r.stdout or r.stderr or "").strip() or "It printed nothing")
        return ToolResult(r.returncode == 0, ("Done. " if r.returncode == 0 else f"It failed with code {r.returncode}. ") + out)

    def _in_konsole(self, full: list, shown: list) -> ToolResult:
        """Run the command in a visible Konsole window that stays open, so the user can watch it and read the output."""
        konsole = shutil.which("konsole")
        if not konsole:
            return ToolResult(False, "Konsole isn't installed")
        ok = self._actions._detach(konsole, "--workdir", str(self._home), "--noclose", "-e", *full)
        return ToolResult(ok, f"Opened Konsole running {' '.join(shown)[:80]}" if ok else "I couldn't open Konsole")

    def _refuse_admin(self, argv: list):
        name = os.path.basename(argv[0])
        if name not in ADMIN_COMMANDS:
            return "As administrator I can only run package, service, log and disk commands such as zypper, apt, systemctl or journalctl"
        if name == "systemctl" and any(a in ADMIN_SYSTEMCTL_BLOCKED for a in argv[1:]):
            return "I won't power off, restart or suspend the computer that way; ask me to shut down or restart and I'll confirm"
        for arg in (a for a in argv[1:] if not a.startswith("-") and (a[:1] in ("/", "~", ".") or "/" in a)):
            try:
                target = self._fileaccess().resolve(arg if arg[:1] in ("/", "~") else str(self._home / arg))
                if self._fileaccess().is_protected(target) and target != self._home:
                    return "That path is protected: keys, passwords and NOVA's own data are never touched"
            except FileAccessError:
                continue                                         # system paths are the point of administrator commands
        return None

    def _refuse(self, argv: list):
        name = os.path.basename(argv[0])
        if name in DENIED_COMMANDS or name.startswith("mkfs"):
            return f"I won't run {name}"
        if name == "rm" and any(a.startswith("-") and ("r" in a.lower() or "recursive" in a) for a in argv[1:]):
            return "I won't delete folders with a command. Ask me to move it to the Trash instead"
        for arg in (a for a in argv[1:] if not a.startswith("-")):
            looks_like_path = arg[:1] in ("/", "~", ".") or "/" in arg
            if not looks_like_path and name not in PATH_COMMANDS:
                continue
            try:                                                # the command runs in the home folder, so relative paths mean "inside home"
                target = self._fileaccess().resolve(arg if arg[:1] in ("/", "~") else str(self._home / arg))
            except FileAccessError:
                if name in PATH_COMMANDS:
                    return f"{name} only works inside your home folder"
                continue                                        # reading something outside home (e.g. /etc/hosts) is fine
            if self._fileaccess().is_protected(target) and target != self._home:
                return "That path is protected: keys, passwords and NOVA's own data are never touched"
        return None

    # ---- files: read, write, edit (home folder only, never keys or passwords) ----
    def _text_path(self, path: str, must_exist: bool):
        raw = path if path[:1] in ("/", "~") else str(self._home / path)
        target = self._fileaccess().resolve(raw)
        if self._fileaccess().is_protected(target) and target != self._home:
            raise ValueError("That place is protected: keys, passwords and NOVA's own data are never touched")
        if target.name in SECRET_NAMES or target.name.lower().endswith(SECRET_SUFFIXES):
            raise ValueError("That looks like a secret (a key, password or token), so I won't read or change it")
        if target.is_symlink() or target.is_dir():
            raise ValueError("That is a folder or a link, not a file")
        if must_exist and not target.is_file():
            raise ValueError("That file doesn't exist")
        return target

    @staticmethod
    def _save(target: Path, text: str, keep_backup: bool) -> None:
        target.parent.mkdir(parents=True, exist_ok=True)
        if keep_backup and target.exists():
            shutil.copy2(target, target.with_name(target.name + "~"))        # editor-style backup: one step back, always
        mode = target.stat().st_mode & 0o777 if target.exists() else 0o644
        fd, tmp = tempfile.mkstemp(dir=target.parent, prefix=".nova-")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(text)
            os.chmod(tmp, mode)
            os.replace(tmp, target)                                       # never leaves a half-written file
        finally:
            Path(tmp).unlink(missing_ok=True)

    def _read_text(self, target: Path) -> str:
        if target.stat().st_size > MAX_FILE_BYTES:
            raise ValueError("That file is too big to edit here")
        try:
            return target.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            raise ValueError("That isn't a text file") from None

    def _do_read_file(self, path: str) -> ToolResult:
        text = self._read_text(self._text_path(path, True))
        return ToolResult(True, f"File {os.path.basename(path)} ({len(text)} characters): " + text[:6000] + (" … (cut)" if len(text) > 6000 else ""),
                          spoken=f"I read {os.path.basename(path)}")

    def _do_write_file(self, path: str, content: str) -> ToolResult:
        target = self._text_path(path, False)
        existed = target.exists()
        self._save(target, content, keep_backup=True)
        return ToolResult(True, f"{'Saved' if existed else 'Created'} {target.name} with {len(content)} characters")

    def _do_append_file(self, path: str, content: str) -> ToolResult:
        target = self._text_path(path, False)
        old = self._read_text(target) if target.exists() else ""
        self._save(target, old + ("" if not old or old.endswith("\n") or content.startswith("\n") else "\n") + content, keep_backup=bool(old))
        return ToolResult(True, f"Added {len(content)} characters to {target.name}")

    def _do_replace_in_file(self, path: str, old: str, new: str) -> ToolResult:
        target = self._text_path(path, True)
        text = self._read_text(target)
        count = text.count(old)
        if count == 0:
            return ToolResult(False, "I couldn't find that exact text in the file")
        if count > 1:
            return ToolResult(False, f"That text appears {count} times; give me a bit more around it so it is unique")
        self._save(target, text.replace(old, new, 1), keep_backup=True)
        return ToolResult(True, f"Changed that part of {target.name}")

    # ---- typing and key presses (the one-time keyboard permission) ----
    NEEDS_PERMISSION = "I need your permission to type and click for you. Run  python -m assistant --grant-keyboard  once, allow it in the window that appears, then ask me again"

    def _keys(self):
        if self._keyboard is None:
            from core.remotekeys import PortalKeyboard
            self._keyboard = PortalKeyboard()
        return self._keyboard

    def _app_exists(self, app: str) -> bool:
        index = getattr(self._actions, "_index", None)
        return (index is not None and index.find(app) is not None) or bool(self._windows and self._windows.find(app))

    def _wait_for_app(self, app: str, timeout: float = 7.0) -> str:
        """Bring `app` to the front (opening it if needed) and wait until it is the active window. Returns "" when ready, else what went wrong."""
        if not self._windows:
            return ""
        deadline = self._clock() + timeout
        win = self._windows.find(app)
        if win is None:
            opened = self._delegate("open_app", {"app": app})
            if not opened.ok:
                return opened.text
        while self._clock() < deadline:
            wins = self._windows.list_windows()
            win = self._windows.find(app, wins)
            if win is not None and win.active:
                return ""
            if win is not None:
                self._windows.focus(win)
            self._sleep(0.6)
        return f"I couldn't bring {app} to the front"

    def _do_type_text(self, text: str, enter: bool, app: str) -> ToolResult:
        from core.remotekeys import KeyboardUnavailable, MAX_TYPED_CHARS
        if not text.strip("\n\t "):
            return ToolResult(False, "There is nothing to type")
        if len(text) > MAX_TYPED_CHARS:
            return ToolResult(False, f"That is too long to type; the limit is {MAX_TYPED_CHARS} characters")
        keyboard = self._keys()
        if not keyboard.has_permission():
            return ToolResult(False, self.NEEDS_PERMISSION)
        if app and not self._app_exists(app):                      # "type check in the morning": "the morning" is not an app, so it was all text
            text, app = f"{text} in {app}", ""
        if app:
            problem = self._wait_for_app(app)
            if problem:
                return ToolResult(False, problem)
            self._sleep(0.4)                                      # let the window finish coming to the front before the first key
        try:
            n = keyboard.type_text(text)
            if enter:
                keyboard.press_keys("enter")
        except KeyboardUnavailable as e:
            return ToolResult(False, str(e))
        return ToolResult(True, f"Typed {n} characters" + (" and pressed Enter" if enter else "") + (f" in {app}" if app else ""))

    def _do_click_on(self, target: str) -> ToolResult:
        from assistant.screen import clean_target, screen_info
        from core.remotekeys import KeyboardUnavailable
        screen = getattr(self._actions, "_screen", None)
        if screen is None or not hasattr(screen, "locate"):
            return ToolResult(False, "The screen guide only works inside the NOVA app")
        label = clean_target(target)
        if not label:
            return ToolResult(False, "Tell me what to click")
        if is_dangerous_click(label):
            return ToolResult(False, f"I won't click {label} by myself. Do that one yourself")
        width, height, screens = (self._screen_info or screen_info)()
        if screens > 1:
            return ToolResult(False, "I can only click when you have one screen connected")
        pointer = self._keys()
        if not pointer.has_permission():
            return ToolResult(False, self.NEEDS_PERMISSION)
        hit, err = screen.locate(label, strict=True)
        if hit is None:
            return ToolResult(False, err)
        if is_dangerous_click(hit.label):
            return ToolResult(False, f"That would click {hit.label}, and I won't do that by myself")
        screen.show_mark(hit)
        self._sleep(RING_DELAY_S)
        try:
            pointer.click_at(hit.cx / hit.width * width, hit.cy / hit.height * height, width, height)
        except (KeyboardUnavailable, ValueError) as e:
            return ToolResult(False, str(e))
        return ToolResult(True, f"Clicked {hit.label}")

    def _do_press_keys(self, keys: str) -> ToolResult:
        from core.remotekeys import KeyboardUnavailable
        keyboard = self._keys()
        if not keyboard.has_permission():
            return ToolResult(False, self.NEEDS_PERMISSION)
        try:
            keyboard.press_keys(keys)
        except (KeyboardUnavailable, ValueError) as e:
            return ToolResult(False, str(e))
        return ToolResult(True, f"Pressed {keys}")

    def _do_trash_files(self, path: str) -> ToolResult:
        r = self._fileaccess().delete([path], "trash")
        if r["failed"]:
            return ToolResult(False, r["failed"][0]["reason"])
        return ToolResult(True, f"Moved {os.path.basename(path.rstrip('/'))} to the Trash")

    def _do_clean_up(self, what: str) -> ToolResult:
        if what not in CLEAN_UP:
            raise ValueError("what must be trash, user_cache or dev_cache")
        if self._cleaner is None:
            from core.storage import UserCleaner
            self._cleaner = UserCleaner()
        r = self._cleaner.clean(what)
        return ToolResult(r.get("status") == "ok", f"{r.get('message', 'Done')}, freed {human(r.get('freed', 0))}")
