"""Web Apps: any website, opened as an app inside NOVA. The list lives in NOVA's settings; each app gets its own persistent browser session
(see core.webapps_view), so signing in once to Gmail, Outlook, YouTube or Instagram keeps you signed in, and one app never sees another's cookies.

This module is pure logic (no Qt): URL checking, which navigations stay inside an app, naming, and the links that start a new e-mail."""
import ipaddress
import json
import re
from dataclasses import asdict, dataclass
from difflib import SequenceMatcher
from urllib.parse import quote, urlsplit

MAX_APPS, MAX_URL_CHARS, MAX_NAME_CHARS = 30, 500, 40
SETTINGS_KEY = "webapps"
DEFAULTS = (("Gmail", "https://mail.google.com/mail/u/0/", False), ("Outlook", "https://outlook.live.com/mail/", False),
            ("YouTube", "https://www.youtube.com/", False), ("Instagram", "https://www.instagram.com/", False),
            ("Browser", "https://duckduckgo.com/", True))          # the one tab that may go to any public https site: where Nova shows pages she found

# Sign-in often hops between a company's own sites: those hops stay inside the app. Everything else opens in your normal browser.
FAMILIES = (
    {"google.com", "youtube.com", "gmail.com", "googleusercontent.com", "gstatic.com", "googleapis.com", "ggpht.com", "ytimg.com"},
    {"live.com", "microsoft.com", "microsoftonline.com", "office.com", "office365.com", "outlook.com", "msftauth.net", "msauth.net", "sharepoint.com", "bing.com"},
    {"instagram.com", "facebook.com", "fbcdn.net", "cdninstagram.com"},
    {"whatsapp.com", "whatsapp.net", "facebook.com"},
)
_TWO_PART_TLDS = {"co", "com", "org", "net", "gov", "ac", "edu"}
_EMAIL = re.compile(r"^[A-Za-z0-9._%+\-']+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}$")


class WebAppError(ValueError):
    """Message is safe to show to the user."""


@dataclass(frozen=True)
class WebApp:
    id: str
    name: str
    url: str
    free: bool = False          # may navigate to any public https site (only the built-in Browser tab)

    @property
    def host(self) -> str:
        return urlsplit(self.url).hostname or ""


def clean_url(raw) -> str:
    """A safe https address from what the user typed ("instagram.com" works), or WebAppError."""
    if not isinstance(raw, str) or not raw.strip() or len(raw) > MAX_URL_CHARS:
        raise WebAppError("Enter a web address")
    text = raw.strip()
    if "://" not in text:
        text = "https://" + text
    try:
        parts = urlsplit(text)
        host, _ = parts.hostname, parts.port
    except ValueError:
        raise WebAppError("That web address isn't valid") from None
    if parts.scheme != "https":
        raise WebAppError("Only secure (https) websites can be added")
    if not host or parts.username or parts.password or "\0" in text or any(c.isspace() for c in text):
        raise WebAppError("That web address isn't valid")
    if host == "localhost" or host.endswith((".local", ".internal", ".lan")) or "." not in host:
        raise WebAppError("Only public websites can be added")
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return text                                   # a normal name, not an IP address
    if not ip.is_global:                              # loopback, 10.x, 192.168.x, 169.254.169.254 (cloud metadata)…
        raise WebAppError("Only public websites can be added")
    return text


def needs_system_browser(url: str) -> bool:
    """Google's own sign-in pages. Google forbids signing in inside embedded browsers ("Use secure browsers": "Couldn't sign you in"),
    so these always go to the user's real browser."""
    try:
        parts = urlsplit(url)
    except ValueError:
        return False
    return parts.scheme == "https" and (parts.hostname or "").lower() == "accounts.google.com"


def popup_action(target: str, page_url: str, app_url: str, free: bool):
    """What a pop-up window (window.open) heading for `target` should do: ("allow", "") for the blank starting page, ("external", url) to open `url` in the
    user's real browser, ("here", target) to load it in the app's own page. Google sign-in sends the SITE itself to the browser (the pop-up could not
    hand its result back to an embedded page, and Google refuses embedded windows); the browser then runs the whole sign-in on the real site."""
    if not target or target == "about:blank":
        return "allow", ""
    if needs_system_browser(target):
        return "external", target  # FIX: pass the actual Google URL, not page_url/app_url
    if navigation_allowed(app_url, target, free):
        return "here", target
    return ("external", target) if target.startswith("https://") else ("drop", "")


def resolve_address(app_url: str, free: bool, text: str) -> str:
    """What the address bar's text means for this app: a web address to load, or "" if it is empty/unusable. Anything that is not an address
    ("capital of france") is a DuckDuckGo search, but only in the free Browser tab; a site's own app only goes to addresses inside that site."""
    from urllib.parse import quote_plus
    text = " ".join(text.split())[:2000]
    if not text:
        return ""
    looks_like_address = " " not in text and ("." in text or "://" in text) and not text.startswith(("javascript:", "data:", "file:", "about:", "chrome:"))
    if looks_like_address:
        url = text if "://" in text else f"https://{text}"
        return url if urlsplit(url).scheme == "https" and urlsplit(url).hostname else ""
    return f"https://duckduckgo.com/?q={quote_plus(text)}&ia=web" if free else ""


def family_of(host: str) -> str:
    """The site a host belongs to: "mail.google.com" -> "google.com", "www.bbc.co.uk" -> "bbc.co.uk"."""
    labels = (host or "").lower().rstrip(".").split(".")
    if len(labels) >= 3 and len(labels[-1]) == 2 and labels[-2] in _TWO_PART_TLDS:
        return ".".join(labels[-3:])
    return ".".join(labels[-2:])


def navigation_allowed(app_url: str, target_url: str, free: bool = False) -> bool:
    """May the app's own window go to `target_url`? Only https, and only within the app's site (or the company's sign-in sites).
    A `free` tab (the Browser) may go to any public https site."""
    if free:
        try:
            clean_url(target_url)
            return urlsplit(target_url).scheme == "https"
        except WebAppError:
            return target_url == "about:blank"
    try:
        target = urlsplit(target_url)
        host, app_host = target.hostname, urlsplit(app_url).hostname
    except ValueError:
        return False
    if target.scheme not in ("https", "about", "blob", "data") or (target.scheme == "https" and not host):
        return False
    if target.scheme != "https":
        return target.scheme == "about"
    fam, app_fam = family_of(host), family_of(app_host or "")
    return fam == app_fam or any(fam in group and app_fam in group for group in FAMILIES)


def _slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:24] or "app"


def _squash(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", text.lower())


class WebAppStore:
    def __init__(self, settings):
        self._settings = settings

    def _load(self) -> list:
        raw = self._settings.get(SETTINGS_KEY)
        if not raw:
            apps = [WebApp(_slug(n), n, u, f) for n, u, f in DEFAULTS]
            self._save(apps)
            return apps
        try:
            apps = [WebApp(str(d["id"]), str(d["name"]), clean_url(d["url"]), bool(d.get("free")) and str(d["id"]) == "browser") for d in json.loads(raw)]
        except (ValueError, KeyError, TypeError, AttributeError, WebAppError):
            return [WebApp(_slug(n), n, u, f) for n, u, f in DEFAULTS]    # a damaged list falls back to the defaults, never a crash
        if not any(a.id == "browser" for a in apps):                      # lists made before the Browser tab existed get it too
            apps.append(WebApp("browser", "Browser", "https://duckduckgo.com/", True))
        return apps

    def _save(self, apps: list) -> None:
        self._settings.set(SETTINGS_KEY, json.dumps([asdict(a) for a in apps]))

    def list(self) -> list:
        return self._load()

    def get(self, app_id: str):
        return next((a for a in self._load() if a.id == app_id), None)

    def add(self, name: str, url: str) -> WebApp:
        name = " ".join(str(name or "").split())
        if not name or len(name) > MAX_NAME_CHARS or not name.isprintable():
            raise WebAppError(f"Give the app a name (up to {MAX_NAME_CHARS} characters)")
        url = clean_url(url)
        apps = self._load()
        if len(apps) >= MAX_APPS:
            raise WebAppError(f"You can have up to {MAX_APPS} web apps")
        if any(_squash(a.name) == _squash(name) for a in apps):
            raise WebAppError(f"There is already a web app called {name}")
        base, taken, n = _slug(name), {a.id for a in apps}, 2
        app_id = base
        while app_id in taken:
            app_id, n = f"{base}-{n}", n + 1
        app = WebApp(app_id, name, url, False)
        self._save([*apps, app])
        return app

    def remove(self, app_id: str) -> bool:
        apps = self._load()
        kept = [a for a in apps if a.id != app_id]
        if len(kept) == len(apps):
            return False
        self._save(kept)
        return True

    def find(self, spoken: str):
        """The web app a spoken name means ("youtube", "you tube", "g mail"), or None."""
        q = _squash(re.sub(r"\b(?:the|my|in nova|web ?app|app)\b", " ", spoken.lower()))
        if not q:
            return None
        best, score = None, 0.0
        for app in self._load():
            n = _squash(app.name)
            s = 1.0 if q == n else 0.9 if len(q) >= 3 and (n.startswith(q) or q.startswith(n)) else SequenceMatcher(None, q, n).ratio()
            if s > score:
                best, score = app, s
        return best if score >= 0.8 else None


def valid_email(value: str) -> bool:
    return bool(_EMAIL.fullmatch(value or "")) and len(value) <= 254


def compose_url(provider: str, to: str = "", subject: str = "", body: str = "") -> str:
    """The link that opens a new, filled-in e-mail in Gmail or Outlook (you press Send). `to` must be a valid address when given."""
    if to and not valid_email(to):
        raise WebAppError("That e-mail address doesn't look right")
    subject, body = subject.strip()[:200], body.strip()[:4000]
    q = lambda v: quote(v, safe="")
    if provider == "gmail":
        return f"https://mail.google.com/mail/?view=cm&fs=1&to={q(to)}&su={q(subject)}&body={q(body)}"
    if provider == "outlook":
        return f"https://outlook.live.com/mail/0/deeplink/compose?to={q(to)}&subject={q(subject)}&body={q(body)}"
    raise WebAppError("I can write e-mails in Gmail or Outlook")


def context_menu_plan(link: str, image: str, selection: str, editable: bool) -> list:
    """Which right-click entries a page gets, in order ("-" is a separator): link actions first, then image, text, and the page's own navigation."""
    plan: list = []
    if link:
        plan += ["open_link_here", "open_link_browser", "copy_link", "-"]
    if image:
        plan += ["copy_image_address", "open_image_browser", "save_image", "-"]
    if selection:
        plan += ["copy", "search_selection", "-"]
    if editable:
        plan += ["cut", "paste", "select_all", "-"]
    plan += ["back", "forward", "reload", "-", "copy_page_url", "open_page_browser", "save_page", "view_source"]
    return plan
