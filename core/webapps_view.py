"""The browser tabs behind NOVA's Web Apps page. Each web app is a real browser view inside NOVA's window, with its OWN persistent session
(cookies, logins) under ~/.local/share/nova/webapps/<id>, separate from every other app and from NOVA's own UI.

What a web app may do: show its site, stay signed in, copy/paste, download into ~/Downloads. What it may not: use the camera, microphone or location,
open windows of its own, or take the view anywhere outside its site — a link to another site opens in your normal browser instead.
Everything public here is safe to call from any thread: the work is queued to the GUI thread."""
import os
import re
import threading
from pathlib import Path

from PySide6.QtCore import QObject, QPoint, QTimer, QUrl, Qt, Signal
from PySide6.QtGui import QColor, QDesktopServices

from core.chromedock import ChromeDock
from core.webapps import family_of, navigation_allowed, needs_system_browser, resolve_address

BLOCKED_EXTENSIONS = (".exe", ".msi", ".bat", ".cmd", ".scr", ".com", ".dll", ".sh", ".desktop", ".jar")


def downloads_dir() -> Path:
    return Path.home() / "Downloads"


def safe_download_name(name: str) -> str:
    """A file name that cannot escape the downloads folder or hide an executable."""
    name = os.path.basename(str(name).replace("\\", "/")).strip().lstrip(".") or "download"
    name = re.sub(r"[^\w.\- ()]", "_", name)[:120]
    return name + ".download" if name.lower().endswith(BLOCKED_EXTENSIONS) else name


def unique_path(folder: Path, name: str) -> Path:
    target, n = folder / name, 1
    stem, dot, ext = name.rpartition(".")
    while target.exists():
        target = folder / (f"{stem} ({n}).{ext}" if dot else f"{name} ({n})")
        n += 1
    return target


def browser_user_agent(default: str) -> str:
    """Present as plain Chrome (which is what the engine is) rather than "QtWebEngine". NOVA does not try to pass an embedded window off as
    something else to get past a site's sign-in: Google's policy is that its sign-in happens in the user's own browser (see needs_system_browser)."""
    return re.sub(r"\s*QtWebEngine/\S+", "", default)


SYSTEM_BROWSER_NOTICE = ("<body style='background:#08080c;color:#ddd;font:15px sans-serif;display:grid;place-items:center;height:100vh;margin:0'>"
                         "<p style='max-width:30em;text-align:center;line-height:1.5'>Google only allows sign-in in a full browser, "
                         "so it was opened in Chrome. Sign in there; this tab stays here.</p></body>")


class WebAppHost(QObject):
    shown = Signal(str)                 # app id that is now visible (GUI thread)
    open_requested = Signal(str, str)   # (app id, optional url): bring NOVA forward on the Web Apps page
    _show, _hide, _nav, _load, _close, _go = Signal(str, int, int, int, int), Signal(), Signal(str, str), Signal(str, str), Signal(str), Signal(str, str)

    def __init__(self, store, data_dir: Path, open_external=None, parent=None):
        super().__init__(parent)
        self._store, self._data = store, Path(data_dir) / "webapps"
        self._external = open_external or (lambda url: QDesktopServices.openUrl(QUrl(url)))
        self._window, self._views, self._profiles, self._pending = None, {}, {}, {}
        self._open_ids, self._lock = set(), threading.Lock()
        self._dock = ChromeDock()                 # Google-login sites run in a real Chrome window kept over NOVA's page (see core/chromedock.py)
        self._docked = set()
        self._info = {}                           # app id -> title and url of the page it shows right now (read from any thread)
        self._locked = lambda: False              # set by the dispatcher: is NOVA locked right now?
        for sig, slot in ((self._show, self._do_show), (self._hide, self._do_hide), (self._nav, self._do_nav), (self._load, self._do_load), (self._close, self._do_close), (self._go, self._do_go)):
            sig.connect(slot)

    def set_lock_check(self, is_locked) -> None:
        """While NOVA is locked no web app may be shown or opened: a native tab floats above NOVA's own page, so the lock screen cannot cover it."""
        self._locked = is_locked

    def attach(self, window) -> None:
        """`window` is NOVA's main window; its `.view` is the page the native tabs sit on top of."""
        self._window = window

    # ---- thread-safe API ----
    def show_app(self, app_id: str, x: int, y: int, w: int, h: int) -> None: self._show.emit(app_id, int(x), int(y), int(w), int(h))
    def hide_all(self) -> None: self._hide.emit()
    def navigate(self, app_id: str, action: str) -> None: self._nav.emit(app_id, action)
    def close_app(self, app_id: str) -> None: self._close.emit(app_id)

    def load_url(self, app_id: str, url: str) -> bool:
        """Open `url` in that app (e.g. a new e-mail in Gmail). False when the address is not inside the app's own site."""
        app = self._store.get(app_id)
        if app is None or self._locked() or not navigation_allowed(app.url, url, app.free):
            return False
        self._load.emit(app_id, url)
        return True

    def go(self, app_id: str, text: str) -> str:
        """The address bar: "loaded", or "external" (outside this app's site: opened in your browser instead), or "invalid"."""
        app = self._store.get(app_id)
        if app is None or self._locked():
            return "invalid"
        url = resolve_address(app.url, app.free, text)
        if not url:
            return "invalid"
        if not navigation_allowed(app.url, url, app.free):
            self._external(url)
            return "external"
        self._go.emit(app_id, url)
        return "loaded"

    def info(self, app_id: str) -> dict:
        with self._lock:
            return dict(self._info.get(app_id, {"title": "", "url": ""}))

    def request_open(self, app_id: str, url: str = "") -> bool:
        if self._store.get(app_id) is None or self._locked():
            return False
        if url and not self.load_url(app_id, url):
            return False
        self.open_requested.emit(app_id, "")
        return True

    def open_in_browser(self, app_id: str) -> bool:
        app = self._store.get(app_id)
        if app is None:
            return False
        self._external(app.url)
        return True

    def uses_chrome(self, app_id: str) -> bool:
        """Does this app need a real Chrome window (Google sign-in refuses embedded browsers)?"""
        app = self._store.get(app_id)
        return bool(app and family_of(app.host) == "google.com" and self._dock.available())

    def is_open(self, app_id: str) -> bool:
        with self._lock:
            return app_id in self._open_ids

    def shutdown(self) -> None:
        """At quit: close every tab and release its session while the GUI still exists (else Qt warns the profile outlived its pages)."""
        for app_id in {*self._views, *self._docked}:
            self._do_close(app_id)
        self._dock.shutdown()

    def forget(self, app_id: str) -> None:
        """The app was removed from the list: close it and delete its saved logins."""
        self.close_app(app_id)
        import shutil
        shutil.rmtree(self._data / app_id, ignore_errors=True)

    # ---- GUI thread ----
    def _profile(self, app_id: str):
        from PySide6.QtWebEngineCore import QWebEngineProfile
        if app_id not in self._profiles:
            base = self._data / app_id
            for sub in ("storage", "cache"):
                (base / sub).mkdir(parents=True, exist_ok=True)
            os.chmod(base, 0o700)
            profile = QWebEngineProfile(f"nova-webapp-{app_id}", self)
            profile.setPersistentStoragePath(str(base / "storage"))
            profile.setCachePath(str(base / "cache"))
            profile.setPersistentCookiesPolicy(QWebEngineProfile.PersistentCookiesPolicy.ForcePersistentCookies)
            profile.setHttpUserAgent(browser_user_agent(profile.httpUserAgent()))
            profile.downloadRequested.connect(self._on_download)
            self._profiles[app_id] = profile
        return self._profiles[app_id]

    def _on_download(self, item) -> None:
        folder = downloads_dir()
        folder.mkdir(parents=True, exist_ok=True)
        target = unique_path(folder, safe_download_name(item.downloadFileName()))
        item.setDownloadDirectory(str(folder))
        item.setDownloadFileName(target.name)
        item.accept()

    def _view(self, app_id: str):
        if app_id in self._views:
            return self._views[app_id]
        app = self._store.get(app_id)
        if app is None or self._window is None:
            return None
        from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineSettings
        from PySide6.QtWebEngineWidgets import QWebEngineView
        host = self

        class Page(QWebEnginePage):
            def acceptNavigationRequest(self, url, nav_type, is_main_frame):
                if is_main_frame and needs_system_browser(url.toString()):
                    host._external(url.toString())          # Google sign-in belongs in the real browser: it refuses embedded windows by policy
                    QTimer.singleShot(0, lambda: self.setHtml(SYSTEM_BROWSER_NOTICE))     # never change the page from inside its own navigation callback: Chromium aborts
                    return False
                if not is_main_frame or navigation_allowed(app.url, url.toString(), app.free):
                    return True
                if url.scheme() == "https":
                    host._external(url.toString())          # another site: your normal browser, not this window
                return False

            def createWindow(self, _type):
                popup = QWebEnginePage(self.profile(), self)       # sign-in pop-ups: judged by where they go, then thrown away
                def decide(url):
                    if url.isEmpty() or url.toString() == "about:blank":
                        return
                    (self.setUrl(url) if navigation_allowed(app.url, url.toString(), app.free) else host._external(url.toString()) if url.scheme() == "https" else None)
                    popup.deleteLater()
                popup.urlChanged.connect(decide)
                return popup

        view = QWebEngineView(self._window)
        page = Page(self._profile(app_id), view)
        page.setBackgroundColor(QColor("#0F1115"))
        page.permissionRequested.connect(self._decide_permission)
        st = page.settings()
        st.setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessFileUrls, False)
        st.setAttribute(QWebEngineSettings.WebAttribute.JavascriptCanAccessClipboard, True)
        st.setAttribute(QWebEngineSettings.WebAttribute.PluginsEnabled, False)
        st.setAttribute(QWebEngineSettings.WebAttribute.ScrollAnimatorEnabled, True)
        view.setPage(page)
        view.setContextMenuPolicy(Qt.ContextMenuPolicy.DefaultContextMenu)
        view.load(QUrl(self._pending.pop(app_id, app.url)))
        view.hide()
        view.titleChanged.connect(lambda t, i=app_id: self._remember(i, title=t))
        view.urlChanged.connect(lambda u, i=app_id: self._remember(i, url=u.toString()))
        self._views[app_id] = view
        with self._lock:
            self._open_ids.add(app_id)
        return view

    @staticmethod
    def _decide_permission(perm) -> None:
        try:
            from PySide6.QtWebEngineCore import QWebEnginePermission
            allowed = {QWebEnginePermission.PermissionType.ClipboardReadWrite}
            perm.grant() if perm.permissionType() in allowed else perm.deny()      # no camera, microphone, location, notifications…
        except Exception:                                            # noqa: BLE001 — anything unexpected is a "no"
            perm.deny()

    def _do_show(self, app_id: str, x: int, y: int, w: int, h: int) -> None:
        if self._locked():
            self._do_hide()
            return
        if self.uses_chrome(app_id) and w >= 50 and h >= 50:
            for other in self._views.values():
                other.hide()
            origin = self._window.view.mapTo(self._window, QPoint(x, y))
            if self._dock.show(app_id, self._store.get(app_id).url, origin.x(), origin.y(), w, h):
                self._docked.add(app_id)
                with self._lock:
                    self._open_ids.add(app_id)
                self.shown.emit(app_id)
                return
        view = self._view(app_id)
        if view is None or w < 50 or h < 50:
            return
        for other_id, other in self._views.items():
            if other_id != app_id:
                other.hide()
        origin = self._window.view.mapTo(self._window, QPoint(x, y))
        view.setGeometry(origin.x(), origin.y(), w, h)
        view.show()
        view.raise_()
        self.shown.emit(app_id)

    def _remember(self, app_id: str, **fields) -> None:
        with self._lock:
            self._info.setdefault(app_id, {"title": "", "url": ""}).update(fields)

    def _do_go(self, app_id: str, url: str) -> None:
        self._do_load(app_id, url)

    def _do_hide(self) -> None:
        self._hide_docked()
        for view in self._views.values():
            view.hide()

    def _do_nav(self, app_id: str, action: str) -> None:
        view = self._views.get(app_id)
        app = self._store.get(app_id)
        if view is None or app is None:
            return
        {"back": view.back, "forward": view.forward, "reload": view.reload, "home": lambda: view.load(QUrl(app.url))}.get(action, lambda: None)()

    def _do_load(self, app_id: str, url: str) -> None:
        view = self._views.get(app_id)
        if view is None:
            self._pending[app_id] = url                  # not created yet: it will start on this page
        else:
            view.load(QUrl(url))

    def _hide_docked(self) -> None:
        for app_id in list(self._docked):
            app = self._store.get(app_id)
            if app is not None:
                self._dock.hide(app.url)

    def _do_close(self, app_id: str) -> None:
        if app_id in self._docked:
            self._docked.discard(app_id)
            app = self._store.get(app_id)
            if app is not None:
                self._dock.close(app_id, app.url)
            with self._lock:
                self._open_ids.discard(app_id)
        view = self._views.pop(app_id, None)
        with self._lock:
            self._open_ids.discard(app_id)
        self._pending.pop(app_id, None)
        with self._lock:
            self._info.pop(app_id, None)
        if view is not None:
            view.hide()
            view.setPage(None)
            view.deleteLater()
        profile = self._profiles.pop(app_id, None)
        if profile is not None:
            profile.deleteLater()
