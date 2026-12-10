"""Native window hosting the Next.js UI in a locked-down Qt WebEngine view.

Security model: UI is served from local files over a private nova:// scheme,
all other network requests are blocked, permissions are denied, navigation and
popups are refused, and the page can only reach the whitelisted Bridge.
"""
import mimetypes
import os
from pathlib import Path

from PySide6.QtCore import QBuffer, QByteArray, QUrl, Qt
from PySide6.QtGui import QColor
from PySide6.QtWebChannel import QWebChannel
from PySide6.QtWebEngineCore import (
    QWebEnginePage, QWebEngineProfile, QWebEngineSettings, QWebEngineUrlRequestInterceptor,
    QWebEngineUrlRequestJob, QWebEngineUrlScheme, QWebEngineUrlSchemeHandler,
)
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import QApplication, QMainWindow

SCHEME = b"nova"
HOME_URL = "nova://app/"
ALLOWED_SCHEMES = {"nova", "qrc", "data", "blob", "about"}


def register_scheme() -> None:
    """Must run before QApplication is created."""
    s = QWebEngineUrlScheme(SCHEME)
    s.setSyntax(QWebEngineUrlScheme.Syntax.Host)
    s.setFlags(QWebEngineUrlScheme.Flag.SecureScheme | QWebEngineUrlScheme.Flag.LocalAccessAllowed
               | QWebEngineUrlScheme.Flag.CorsEnabled | QWebEngineUrlScheme.Flag.FetchApiAllowed)
    QWebEngineUrlScheme.registerScheme(s)


def dev_url() -> str | None:
    """Optional hot-reload server; only loopback addresses are honored."""
    u = os.environ.get("NOVA_DEV_URL", "")
    ok = u.startswith(("http://127.0.0.1:", "http://localhost:"))
    return u if ok else None


class SchemeHandler(QWebEngineUrlSchemeHandler):
    def __init__(self, root: Path, parent=None, art=None):
        super().__init__(parent)
        self._root = root.resolve()
        self._art = art          # track id -> (jpeg bytes, mime) for nova://art/<id>: thumbnails the music library made

    def _resolve(self, url_path: str):
        rel = url_path.lstrip("/")
        for cand in (rel, rel + "/index.html", rel + ".html"):
            p = (self._root / (cand or "index.html")).resolve()
            if p.is_relative_to(self._root) and p.is_file():  # blocks ../ traversal
                return p
        return None

    def _serve_art(self, job: QWebEngineUrlRequestJob) -> None:
        got = self._art(job.requestUrl().path().strip("/")) if self._art else None
        if not got:
            job.fail(QWebEngineUrlRequestJob.Error.UrlNotFound)
            return
        buf = QBuffer(job)
        buf.setData(QByteArray(got[0]))
        buf.open(QBuffer.OpenModeFlag.ReadOnly)
        job.reply(got[1].encode(), buf)

    def requestStarted(self, job: QWebEngineUrlRequestJob):
        if job.requestUrl().host() == "art":
            self._serve_art(job)
            return
        path = self._resolve(job.requestUrl().path())
        if path is None:
            job.fail(QWebEngineUrlRequestJob.Error.UrlNotFound)
            return
        buf = QBuffer(job)
        buf.setData(QByteArray(path.read_bytes()))
        buf.open(QBuffer.OpenModeFlag.ReadOnly)
        mime = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        job.reply(mime.encode(), buf)


class Interceptor(QWebEngineUrlRequestInterceptor):
    """Second layer behind the page CSP: no request leaves the machine."""

    def __init__(self, dev: str | None, parent=None):
        super().__init__(parent)
        self._dev_host = QUrl(dev).host() if dev else None

    def interceptRequest(self, info):
        u = info.requestUrl()
        if u.scheme() in ALLOWED_SCHEMES or (self._dev_host and u.host() == self._dev_host):
            return
        info.block(True)


class NovaPage(QWebEnginePage):
    def __init__(self, profile, dev: str | None):
        super().__init__(profile)
        self._dev_host = QUrl(dev).host() if dev else None
        self.permissionRequested.connect(lambda perm: perm.deny())
        self.setBackgroundColor(QColor("#0F1115"))

    def acceptNavigationRequest(self, url, nav_type, is_main_frame):
        return url.scheme() == "nova" or bool(self._dev_host and url.host() == self._dev_host)

    def createWindow(self, _type):
        return None  # no popups


DISCARD_AFTER_MS = 5_000       # NOVA hidden in the tray for this long: its web page (150 MB-700 MB with an animated background) is freed; it loads again in about 2 s


class PageDiscarder:
    """Frees the web page's memory while NOVA sits in the tray, and brings it back when the window is shown (the unlock state lives in the engine,
    so the reloaded page is not asked to log in again)."""

    def __init__(self, page, is_visible, delay_ms: int = DISCARD_AFTER_MS, on_discard=None):
        from PySide6.QtCore import QTimer
        self._page, self._visible, self.discarded, self._on_discard = page, is_visible, False, on_discard
        self._timer = QTimer()
        self._timer.setSingleShot(True)
        self._timer.setInterval(delay_ms)
        self._timer.timeout.connect(self.fire)

    def schedule(self) -> None:
        self._timer.start()

    def fire(self) -> None:
        if self._visible() or self.discarded:
            return
        from PySide6.QtWebEngineCore import QWebEnginePage
        self._page.setLifecycleState(QWebEnginePage.LifecycleState.Discarded)
        self.discarded = True
        if self._on_discard:
            self._on_discard()

    def restore(self) -> None:
        self._timer.stop()
        if self.discarded:
            from PySide6.QtWebEngineCore import QWebEnginePage
            self._page.setLifecycleState(QWebEnginePage.LifecycleState.Active)
            self.discarded = False


class MainWindow(QMainWindow):
    def __init__(self, bridge, web_root: Path, use_tray: bool = False, art=None):
        super().__init__()
        self.use_tray, self.quitting = use_tray, False
        self.setWindowTitle("NOVA")
        self.resize(1280, 800)
        self.setMinimumSize(900, 600)
        dev = dev_url()

        self._profile = QWebEngineProfile(self)  # off-the-record: nothing cached to disk
        self._handler = SchemeHandler(web_root, self, art)
        self._profile.installUrlSchemeHandler(SCHEME, self._handler)
        self._interceptor = Interceptor(dev, self)
        self._profile.setUrlRequestInterceptor(self._interceptor)

        self._page = NovaPage(self._profile, dev)
        st = self._page.settings()
        st.setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessRemoteUrls, False)
        st.setAttribute(QWebEngineSettings.WebAttribute.JavascriptCanOpenWindows, False)
        st.setAttribute(QWebEngineSettings.WebAttribute.PluginsEnabled, False)
        st.setAttribute(QWebEngineSettings.WebAttribute.WebGLEnabled, True)
        st.setAttribute(QWebEngineSettings.WebAttribute.DnsPrefetchEnabled, False)

        bridge.setParent(self)  # keep alive: QWebChannel does not own registered objects
        self._bridge = bridge
        self._channel = QWebChannel(self._page)
        self._channel.registerObject("bridge", bridge)
        self._page.setWebChannel(self._channel)

        self.view = QWebEngineView(self)
        self.view.setPage(self._page)
        if not dev:
            self.view.setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)
        self.setCentralWidget(self.view)
        self._url, self._loaded, self._ready, self._after_load = QUrl(dev or HOME_URL), False, False, []
        self._page.loadFinished.connect(self._on_load_finished)
        self._discarder = PageDiscarder(self._page, self.isVisible, on_discard=self._not_ready)   # the page is only loaded once the window is first shown

    # ---- tray / lifecycle
    on_shown = None   # optional callback: ask the compositor itself to bring the window forward (see core.kwin.activate_main_window)

    def show_window(self):
        self.showNormal()
        self.raise_()
        self.activateWindow()
        if self.on_shown:
            self.on_shown()

    def hideEvent(self, event):
        super().hideEvent(event)
        self._discarder.schedule()

    def showEvent(self, event):
        super().showEvent(event)
        if not self._loaded:                      # first time on screen (NOVA may have started straight into the tray): load the page now
            self._loaded = True
            self.view.load(self._url)
        self._discarder.restore()

    def _not_ready(self) -> None:
        self._ready = False

    def _on_load_finished(self, ok: bool) -> None:
        self._ready = bool(ok)
        pending, self._after_load = self._after_load, []
        for js in pending:
            self.view.page().runJavaScript(js)

    def run_js(self, js: str) -> None:
        """Run script in the page once it has loaded (it may be loading right now: after a start in the tray, or after being freed)."""
        if self._ready:
            self.view.page().runJavaScript(js)
        else:
            self._after_load.append(js)

    def quit_app(self):
        self.quitting = True
        QApplication.quit()

    def closeEvent(self, event):
        if self.use_tray and not self.quitting:
            self.hide()  # close button hides to tray
            event.ignore()
            return
        event.accept()
        QApplication.quit()

    def shutdown(self):
        """Release web objects in order so Qt exits cleanly (called on aboutToQuit)."""
        self._bridge.shutdown()
        self.view.setPage(None)
        self._page.deleteLater()
