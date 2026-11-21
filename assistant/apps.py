"""Installed-application index built from freedesktop .desktop files, with forgiving name matching so "open vs code",
"open the browser" or "open fire fox" all find the right program."""
import os
import re
import shlex
from dataclasses import dataclass
from difflib import SequenceMatcher
from pathlib import Path

MIN_MATCH_SCORE = 0.72
ALIASES = {"browser": "web browser", "internet": "web browser", "vs code": "visual studio code", "vscode": "visual studio code",
           "code": "visual studio code", "terminal": "terminal", "files": "files", "file manager": "files",
           "settings": "system settings", "text editor": "text editor", "calculator": "calculator", "music": "music"}
_EXEC_CODES = re.compile(r"\s%[fFuUdDnNickvm]")


@dataclass(frozen=True)
class App:
    desktop_id: str            # e.g. "firefox.desktop" -> launched with `gtk-launch firefox`
    name: str
    generic_name: str
    keywords: tuple
    binary: str                # basename of Exec, used to close it again
    path: str = ""             # the .desktop file itself (for `gio launch`)
    exec_argv: tuple = ()      # the Exec line without %U-style codes: the last-resort way to start it
    comment: str = ""          # "Video editor", "Chat and video calls": lets "an app that edits video" find Kdenlive


def app_dirs() -> list:
    data_home = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share")
    system = os.environ.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share"
    dirs = [data_home / "applications", *(Path(d) / "applications" for d in system.split(":") if d)]
    return [d for d in dirs if d.is_dir()] + [Path("/var/lib/flatpak/exports/share/applications"),
                                              Path.home() / ".local/share/flatpak/exports/share/applications"]


def parse_desktop(path: Path):
    entry, in_main = {}, False
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return None
    for line in lines:
        line = line.strip()
        if line.startswith("["):
            in_main = line == "[Desktop Entry]"
        elif in_main and "=" in line and not line.startswith("#"):
            key, _, value = line.partition("=")
            entry.setdefault(key.strip(), value.strip())      # unlocalised keys only: Name[de] has a bracket in the key
    if entry.get("Type") != "Application" or entry.get("NoDisplay") == "true" or entry.get("Hidden") == "true":
        return None
    exec_line = _EXEC_CODES.sub("", " " + entry.get("Exec", "")).strip().split()
    binary = os.path.basename(exec_line[0]) if exec_line else ""
    if not entry.get("Name") or not binary:
        return None
    keywords = tuple(k.lower() for k in entry.get("Keywords", "").split(";") if k)
    try:
        argv = tuple(shlex.split(_EXEC_CODES.sub("", " " + entry.get("Exec", "")).strip()))
    except ValueError:
        argv = ()
    return App(path.name, entry["Name"], entry.get("GenericName", ""), keywords, binary, str(path), argv, entry.get("Comment", ""))


def _squash(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", s.lower())


class AppIndex:
    def __init__(self, apps):
        self._apps = tuple(apps)

    @classmethod
    def scan(cls, dirs=None):
        seen = {}
        for d in (dirs if dirs is not None else app_dirs()):
            for path in sorted(d.glob("*.desktop")):
                if path.name not in seen:                 # earlier directories (user) override later ones (system)
                    app = parse_desktop(path)
                    if app:
                        seen[path.name] = app
        return cls(seen.values())

    @staticmethod
    def _word_score(query: str, app: App) -> float:
        """All the words asked for are in the app's name: the fewer extra words, the better ("chrome" -> "Google Chrome" beats
        "Chrome Remote Desktop"; "code" -> "Visual Studio Code")."""
        q = re.findall(r"[a-z0-9]+", query.lower())
        words = re.findall(r"[a-z0-9]+", app.name.lower())
        if not q or not all(w in words for w in q):
            return 0.0
        return 0.88 + 0.12 * len(q) / len(words)

    def search(self, query: str, limit: int = 5) -> list:
        """Apps whose name, kind ("Web Browser"), keywords or description mention what was asked for — "video editor", "pdf", "chat"."""
        words = [w for w in re.findall(r"[a-z0-9]+", query.lower()) if w not in ("app", "apps", "application", "program", "software", "an", "a", "the", "for", "that", "can", "to", "my")]
        if not words:
            return []
        scored = []
        for app in self._apps:
            hay = re.findall(r"[a-z0-9]+", " ".join([app.name, app.generic_name, app.comment, *app.keywords]).lower())
            hits = sum(1 for w in words if any(h == w or (len(w) >= 4 and h.startswith(w)) for h in hay))
            if hits:
                name_hit = sum(1 for w in words if w in app.name.lower())
                scored.append((hits / len(words) + 0.2 * name_hit, -len(app.name), app))
        return [a for _, _, a in sorted(scored, key=lambda t: (t[0], t[1]), reverse=True)[:limit]]

    def names(self) -> list:
        return [a.name for a in self._apps]

    def __len__(self):
        return len(self._apps)

    def _score(self, query: str, app: App) -> float:
        q = _squash(query)
        names = [_squash(app.name), _squash(app.binary), *(_squash(k) for k in app.keywords)]
        generic = _squash(app.generic_name)
        best = self._word_score(query, app)
        for n in names:
            if not n:
                continue
            if q == n:
                return 1.0
            if len(q) >= 3 and n.startswith(q):
                best = max(best, 0.9)
            elif len(q) >= 4 and q in n:
                best = max(best, 0.8)
            best = max(best, SequenceMatcher(None, q, n).ratio())
        if generic and q == generic:
            best = max(best, 0.85)
        return best

    def match(self, query: str):
        """(best App, score 0..1) or (None, 0.0) below the match threshold. Aliases ("browser" -> web browser) are tried first."""
        query = ALIASES.get(query.lower().strip(), query)
        if not _squash(query):
            return None, 0.0
        scored = sorted(((self._score(query, a), a) for a in self._apps), key=lambda s: (-s[0], len(s[1].name)))
        return (scored[0][1], scored[0][0]) if scored and scored[0][0] >= MIN_MATCH_SCORE else (None, 0.0)

    def find(self, query: str):
        return self.match(query)[0]
