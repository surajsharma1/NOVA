"""The browser tabs behind NOVA's Web Apps page. Each web app is a real browser view inside NOVA's window, with its OWN persistent session
(cookies, logins) under ~/.local/share/nova/webapps/<id>, separate from every other app and from NOVA's own UI.

What a web app may do: show its site, stay signed in, copy/paste, download into ~/Downloads. What it may not: use the camera, microphone or location,
open windows of its own, or take the view anywhere outside its site — a link to another site opens in your normal browser instead.
Everything public here is safe to call from any thread: the work is queued to the GUI thread."""
import logging
import os
import re
import threading
import webbrowser
from pathlib import Path

from PySide6.QtCore import QObject, QPoint, QTimer, QUrl, Qt, Signal
from PySide6.QtGui import QColor, QDesktopServices
from PySide6.QtWidgets import QApplication, QDialog, QHBoxLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout

from core.chromedock import ChromeDock
from core.webapps import context_menu_plan, family_of, navigation_allowed, needs_system_browser, popup_action, resolve_address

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
    """Present as plain Chrome (which is what the engine is) rather than "QtWebEngine".
    Google's sign-in refuses embedded browsers that identify as QtWebEngine."""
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
        self._external = open_external or self._open_in_browser
        self._window, self._views, self._profiles, self._pending = None, {}, {}, {}
        self._popups, self._prompts = {}, {}
        self._open_ids, self._lock = set(), threading.Lock()
        self._dock = ChromeDock()                 # Google-login sites run in a real Chrome window kept over NOVA's page (see core/chromedock.py)
        self._docked = set()
        self._info = {}                           # app id -> title and url of the page it shows right now (read from any thread)
        self._locked = lambda: False              # set by the dispatcher: is NOVA locked right now?
        for sig, slot in ((self._show, self._do_show), (self._hide, self._do_hide), (self._nav, self._do_nav), (self._load, self._do_load), (self._close, self._do_close), (self._go, self._do_go)):
            sig.connect(slot)

    @staticmethod
    def _open_in_browser(url: str) -> None:
        """Open a URL in the user's default browser. Tries Qt first, then Python's webbrowser."""
        try:
            QDesktopServices.openUrl(QUrl(url))
        except Exception:  # noqa: BLE001 — Qt may not have a handler on this system
            pass
        try:
            webbrowser.open(url)
        except Exception:  # noqa: BLE001 — best effort
            pass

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
                    target = url.toString()
                    QTimer.singleShot(0, lambda u=target: host._prompt_signin(app_id, u))     # never change/prompt inside Chromium's navigation callback
                    return False
                if not is_main_frame or navigation_allowed(app.url, url.toString(), app.free):
                    return True
                if url.scheme() == "https":
                    host._external(url.toString())          # another site: your normal browser, not this window
                return False

            def createWindow(self, _type):
                owner = self

                class Popup(QWebEnginePage):                       # sign-in pop-ups: judged by where they go, then either prompted, loaded here, or discarded
                    def __init__(self, *args):
                        super().__init__(*args)
                        self._done = False
                        self._popup_mode = False
                        self.urlChanged.connect(lambda u: self._decide(u))         # second chance: some pop-ups only show their address once loading starts

                    def _decide(self, url) -> bool:
                        """True: let the blank starting page load (or navigate when opened as a pop-up). Otherwise handle once."""
                        if self._popup_mode:
                            return url.scheme().lower() in ("https", "about", "blob", "data")
                        what, where = popup_action(url.toString(), owner.url().toString(), app.url, app.free)
                        if what == "allow":
                            return True
                        if not self._done:
                            self._done = True
                            target = url.toString()
                            logging.getLogger("nova.webapps").info("pop-up to %s: %s", url.host(), what)
                            if what == "external":
                                QTimer.singleShot(0, lambda u=target, p=self: host._prompt_signin(app_id, u, p))
                                return False
                            if what == "here":
                                QTimer.singleShot(0, lambda: owner.setUrl(QUrl(where)))
                            QTimer.singleShot(0, self.deleteLater)
                        return False

                    def acceptNavigationRequest(self, url, nav_type, is_main_frame):
                        if self._popup_mode:
                            return True if not is_main_frame else url.scheme().lower() in ("https", "about", "blob", "data")
                        return True if not is_main_frame else self._decide(url)

                return Popup(self.profile(), self)

        view = self._make_view(QWebEngineView, app_id)
        page = Page(self._profile(app_id), view)
        page.setBackgroundColor(QColor("#0F1115"))
        page.permissionRequested.connect(self._decide_permission)
        st = page.settings()
        st.setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessFileUrls, False)
        st.setAttribute(QWebEngineSettings.WebAttribute.JavascriptCanAccessClipboard, True)
        st.setAttribute(QWebEngineSettings.WebAttribute.PluginsEnabled, False)
        st.setAttribute(QWebEngineSettings.WebAttribute.ScrollAnimatorEnabled, True)
        view.setPage(page)
        view.load(QUrl(self._pending.pop(app_id, app.url)))
        view.hide()
        view.titleChanged.connect(lambda t, i=app_id: self._remember(i, title=t))
        view.urlChanged.connect(lambda u, i=app_id: self._remember(i, url=u.toString()))
        self._views[app_id] = view
        with self._lock:
            self._open_ids.add(app_id)
        return view

    def _make_view(self, base, app_id: str):
        """A web view whose right-click menu has link, image, text and page actions (copy link, open in browser, back/forward…)."""
        host = self

        class View(base):
            def contextMenuEvent(self, event):
                host._show_context_menu(self, app_id, event.globalPos())

        return View(self._window)

    def _show_context_menu(self, view, app_id: str, global_pos) -> None:
        from PySide6.QtGui import QAction
        from PySide6.QtWebEngineCore import QWebEnginePage
        from PySide6.QtWidgets import QMenu
        req = view.lastContextMenuRequest()
        link = req.linkUrl().toString() if req is not None and req.linkUrl().isValid() else ""
        image = req.mediaUrl().toString() if req is not None and req.mediaUrl().isValid() and req.mediaType().name == "MediaTypeImage" else ""
        selection = (req.selectedText() if req is not None else "") or ""
        editable = bool(req is not None and req.isContentEditable())
        page, clip = view.page(), QApplication.clipboard()
        app = self._store.get(app_id)
        W = QWebEnginePage.WebAction
        copy_text = lambda t: clip.setText(t) if clip is not None else None
        page_url = view.url().toString()
        actions = {
            "open_link_here": ("Open link here", lambda: self._open_link_here(view, app, link)),
            "open_link_browser": ("Open link in browser", lambda: self._external(link)),
            "copy_link": ("Copy link address", lambda: copy_text(link)),
            "copy_image_address": ("Copy image address", lambda: copy_text(image)),
            "open_image_browser": ("Open image in browser", lambda: self._external(image)),
            "save_image": ("Save image", lambda: page.triggerAction(W.DownloadImageToDisk)),
            "copy": ("Copy", lambda: page.triggerAction(W.Copy)),
            "search_selection": ("Search the web for selection", lambda: self._external("https://duckduckgo.com/?q=" + __import__("urllib.parse").parse.quote_plus(selection[:200]))),
            "cut": ("Cut", lambda: page.triggerAction(W.Cut)),
            "paste": ("Paste", lambda: page.triggerAction(W.Paste)),
            "select_all": ("Select all", lambda: page.triggerAction(W.SelectAll)),
            "back": ("Back", view.back), "forward": ("Forward", view.forward), "reload": ("Reload", view.reload),
            "copy_page_url": ("Copy page address", lambda: copy_text(page_url)),
            "open_page_browser": ("Open page in browser", lambda: self._external(page_url)),
            "save_page": ("Save page", lambda: page.triggerAction(W.SavePage)),
            "view_source": ("View page source", lambda: page.triggerAction(W.ViewSource)),
        }
        menu = QMenu(view)
        for key in context_menu_plan(link, image, selection, editable):
            if key == "-":
                if menu.actions() and not menu.actions()[-1].isSeparator():
                    menu.addSeparator()
                continue
            label, fn = actions[key]
            act = QAction(label, menu)
            act.triggered.connect(lambda _=False, f=fn: f())
            if key == "back":
                act.setEnabled(page.history().canGoBack())
            if key == "forward":
                act.setEnabled(page.history().canGoForward())
            menu.addAction(act)
        menu.popup(global_pos)

    def _open_link_here(self, view, app, link: str) -> None:
        if app is not None and navigation_allowed(app.url, link, app.free):
            view.load(QUrl(link))
        else:
            self._external(link)                  # outside this app's site: your normal browser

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

    def _prompt_signin(self, app_id: str, url: str, popup_page=None) -> None:
        """Ask how to handle a sign-in / external pop-up.
        Google sign-in opens in ChromeDock (real Chrome window) because Google blocks
        sign-in inside embedded webviews."""
        from core.webapps import needs_system_browser
        google_signin = needs_system_browser(url)

        prev = self._prompts.pop(app_id, None)
        if prev is not None:
            prev.close()
        dlg = QDialog(self._window)
        dlg.setWindowTitle("Sign-in")
        dlg.setWindowModality(Qt.WindowModality.WindowModal)
        dlg.setMinimumWidth(480)
        dlg.setStyleSheet(
            "QDialog { background: #12141a; color: #e6e8ef; border: 1px solid rgba(255,255,255,0.14); border-radius: 12px; }"
            "QLabel { color: #e6e8ef; font-size: 13px; }"
            "QLineEdit { background: #0b0c10; color: #b4bbd0; border: 1px solid rgba(255,255,255,0.14); border-radius: 8px; padding: 6px 10px; font-size: 12px; }"
            "QPushButton { background: rgba(255,255,255,0.08); color: #e6e8ef; border: 1px solid rgba(255,255,255,0.14); border-radius: 8px; padding: 7px 14px; font-size: 13px; }"
            "QPushButton:hover { background: rgba(255,255,255,0.16); }"
            "QPushButton#primary { background: #4f6ef7; border-color: #6b85ff; color: #ffffff; font-weight: 600; }"
            "QPushButton#primary:hover { background: #5e7bff; }"
        )
        layout = QVBoxLayout(dlg)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(12)

        if google_signin:
            layout.addWidget(QLabel("This site wants to sign in with Google. Sign in inside NOVA (pop-up), or in your browser."))
        else:
            layout.addWidget(QLabel("Choose how to open this sign-in page:"))
        url_box = QLineEdit(url, dlg)
        url_box.setReadOnly(True)
        url_box.setCursorPosition(0)
        layout.addWidget(url_box)

        row = QHBoxLayout()
        row.setSpacing(8)
        copy_btn = QPushButton("Copy URL", dlg)
        browser_btn = QPushButton("Open in Browser", dlg)
        browser_btn.setObjectName("primary")
        cancel_btn = QPushButton("Cancel", dlg)
        row.addWidget(copy_btn)
        popup_btn = QPushButton("Open in Pop-up", dlg)
        row.addWidget(popup_btn)
        row.addWidget(browser_btn)
        row.addWidget(cancel_btn)
        layout.addLayout(row)

        kept_page = {"value": False}
        closed = {"value": False}

        def copy_url():
            cb = QApplication.clipboard()
            if cb is not None:
                cb.setText(url)
            copy_btn.setText("Copied!")
            QTimer.singleShot(1500, lambda: copy_btn.setText("Copy URL") if not closed["value"] else None)

        def open_popup():
            kept_page["value"] = True
            dlg.accept()
            self._open_popup(app_id, url, popup_page)

        def open_browser():
            dlg.accept()
            self._external(url)

        def cleanup():
            if closed["value"]:
                return
            closed["value"] = True
            self._prompts.pop(app_id, None)
            if popup_page is not None and not kept_page["value"]:
                popup_page.deleteLater()
            dlg.deleteLater()

        copy_btn.clicked.connect(copy_url)
        popup_btn.clicked.connect(open_popup)
        browser_btn.clicked.connect(open_browser)
        cancel_btn.clicked.connect(dlg.reject)
        dlg.finished.connect(lambda _res: cleanup())

        self._prompts[app_id] = dlg
        dlg.open()

    def _open_chrome_dock_for_signin(self, app_id: str, url: str) -> bool:
        """Open Google sign-in URL in a real Chrome window because Google blocks
        sign-in inside embedded webviews."""
        import logging
        log = logging.getLogger("nova.webapps")
        # No main window yet (e.g. tests) - let the dialog handle it
        if self._window is None:
            return False
        # Try ChromeDock first (KDE/Wayland: keeps Chrome window over NOVA's page)
        try:
            if self._dock.available():
                from PySide6.QtCore import QPoint
                origin = self._window.view.mapTo(self._window, QPoint(100, 100))
                if self._dock.show(app_id, url, origin.x(), origin.y(), 600, 700):
                    self._docked.add(app_id)
                    log.info(f"ChromeDock opened: {url}")
                    return True
        except Exception as e:
            log.info(f"ChromeDock failed: {e}")
            pass
        # Fallback: open in system Chrome directly
        try:
            import webbrowser
            webbrowser.open(url)
            log.info(f"Opened Chrome directly: {url}")
            return True
        except Exception as e:
            log.info(f"Direct browser open failed: {e}")
            pass
        return False

    def _open_popup(self, app_id: str, url: str, popup_page=None) -> None:
        """Open `url` in a dedicated in-app QWebEngineView pop-up window sharing the app's session profile."""
        from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineSettings
        from PySide6.QtWebEngineWidgets import QWebEngineView

        dlg = QDialog(self._window, Qt.WindowType.Window)
        dlg.setWindowTitle(QUrl(url).host() or "Sign-in")
        dlg.resize(520, 680)
        dlg.setStyleSheet("QDialog { background: #0F1115; }")
        layout = QVBoxLayout(dlg)
        layout.setContentsMargins(0, 0, 0, 0)

        view = QWebEngineView(dlg)
        if popup_page is not None:
            popup_page._popup_mode = True
            popup_page.setParent(view)
            page = popup_page
        else:
            class PopupPage(QWebEnginePage):
                def acceptNavigationRequest(self, nav_url, nav_type, is_main_frame):
                    return True if not is_main_frame else nav_url.scheme().lower() in ("https", "about", "blob", "data")

                def createWindow(self, _type):
                    return None

            page = PopupPage(self._profile(app_id), view)

        page.setBackgroundColor(QColor("#0F1115"))
        page.permissionRequested.connect(self._decide_permission)
        st = page.settings()
        st.setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessFileUrls, False)
        st.setAttribute(QWebEngineSettings.WebAttribute.JavascriptCanAccessClipboard, True)
        st.setAttribute(QWebEngineSettings.WebAttribute.PluginsEnabled, False)
        view.setPage(page)
        layout.addWidget(view)

        entry = (dlg, view, page)
        self._popups.setdefault(app_id, []).append(entry)

        page.windowCloseRequested.connect(dlg.close)
        page.titleChanged.connect(lambda t: dlg.setWindowTitle(t or QUrl(url).host() or "Sign-in"))

        cleaned = {"value": False}

        def cleanup():
            if cleaned["value"]:
                return
            cleaned["value"] = True
            entries = self._popups.get(app_id, [])
            if entry in entries:
                entries.remove(entry)
            view.setPage(None)
            page.deleteLater()
            view.deleteLater()
            dlg.deleteLater()

        dlg.finished.connect(lambda _res: cleanup())
        view.load(QUrl(url))
        dlg.show()

    def _close_popups(self, app_id: str) -> None:
        prompt = self._prompts.pop(app_id, None)
        if prompt is not None:
            prompt.close()
        for dlg, view, page in list(self._popups.pop(app_id, [])):
            dlg.close()
            view.setPage(None)
            page.deleteLater()
            view.deleteLater()
            dlg.deleteLater()

    def _do_close(self, app_id: str) -> None:
        self._close_popups(app_id)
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
