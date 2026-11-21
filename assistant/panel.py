"""The browser tab inside the floating conversation window: search results and pages appear right under the answer, sized by the conversation.

One real browser view (no header or buttons) with its own saved session. It may go to any public https site (you click
links in it like in any browser) but never to a private address, a non-https page or a file; it cannot use the camera, microphone or location,
cannot open windows of its own, and downloads are ignored."""
import os
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

from PySide6.QtCore import QObject, QTimer, QUrl, Qt, Signal
from PySide6.QtGui import QColor, QDesktopServices, QPainterPath, QRegion
from PySide6.QtWidgets import QVBoxLayout, QWidget

from core.webapps import navigation_allowed, needs_system_browser
from core.webapps_view import SYSTEM_BROWSER_NOTICE, browser_user_agent

PANEL_HEIGHT = 380
RADIUS = 18
ZOOM = 0.85                      # a little smaller than normal: the window is narrow, so more of the answer fits
HEADER_STYLE = """
QWidget#tab { background: #08080c; border: 1px solid rgba(255,255,255,0.17); border-radius: 18px; }
"""


def themed(url: str) -> str:
    """DuckDuckGo pages in its dark theme (matches the window); every other address is returned unchanged."""
    parts = urlsplit(url)
    if (parts.hostname or "").lower() not in ("duckduckgo.com", "www.duckduckgo.com") or "kae=" in parts.query:
        return url
    return urlunsplit(parts._replace(query=(parts.query + "&" if parts.query else "") + "kae=d"))


class RoundedWidget(QWidget):
    """Keeps its corners rounded (the window above it is a rounded pill) whatever size it is animated to."""
    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        path = QPainterPath()
        path.addRoundedRect(self.rect().toRectF(), RADIUS, RADIUS)
        self.setMask(QRegion(path.toFillPolygon().toPolygon()))


class PageTab(QObject):
    """The widget to put in the window (`widget`), plus load/close. Everything about browsing lives here so the window itself stays simple."""
    closed = Signal()

    def __init__(self, data_dir: Path, open_external=None, parent=None):
        super().__init__(parent)
        from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineProfile, QWebEngineSettings
        from PySide6.QtWebEngineWidgets import QWebEngineView
        self._external = open_external or (lambda url: QDesktopServices.openUrl(QUrl(url)))
        self.widget = RoundedWidget()
        self.widget.setObjectName("tab")
        self.widget.setStyleSheet(HEADER_STYLE)
        self.widget.hide()
        base = Path(data_dir) / "assistant_panel"
        for sub in ("storage", "cache"):
            (base / sub).mkdir(parents=True, exist_ok=True)
        os.chmod(base, 0o700)
        profile = QWebEngineProfile("nova-assistant-panel", self)
        profile.setPersistentStoragePath(str(base / "storage"))
        profile.setCachePath(str(base / "cache"))
        profile.setPersistentCookiesPolicy(QWebEngineProfile.PersistentCookiesPolicy.ForcePersistentCookies)
        profile.setHttpUserAgent(browser_user_agent(profile.httpUserAgent()))
        profile.downloadRequested.connect(lambda item: item.cancel())
        tab = self

        class Page(QWebEnginePage):
            def acceptNavigationRequest(self, url, nav_type, is_main_frame):
                if is_main_frame and needs_system_browser(url.toString()):
                    tab._external(url.toString())
                    QTimer.singleShot(0, lambda: self.setHtml(SYSTEM_BROWSER_NOTICE))     # see core/webapps_view.py: deferred, never inside the callback
                    return False
                return not is_main_frame or navigation_allowed("https://x.invalid/", url.toString(), free=True)

            def createWindow(self, _type):               # a link that wants a new window loads here instead
                popup = QWebEnginePage(self.profile(), self)
                popup.urlChanged.connect(lambda u: (self.setUrl(u) if u.toString() not in ("", "about:blank") and navigation_allowed("https://x.invalid/", u.toString(), free=True) else None,
                                                   popup.deleteLater() if u.toString() not in ("", "about:blank") else None))
                return popup

        self.view = QWebEngineView()
        self.page = Page(profile, self.view)
        self.page.setBackgroundColor(QColor("#08080c"))
        self.page.permissionRequested.connect(lambda perm: perm.deny())
        st = self.page.settings()
        st.setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessFileUrls, False)
        st.setAttribute(QWebEngineSettings.WebAttribute.PluginsEnabled, False)
        st.setAttribute(QWebEngineSettings.WebAttribute.ShowScrollBars, False)
        self.view.setPage(self.page)
        self.view.setZoomFactor(ZOOM)

        column = QVBoxLayout(self.widget)
        column.setContentsMargins(1, 1, 1, 1)         # just the page: no header, no buttons
        column.setSpacing(0)
        column.addWidget(self.view, 1)

    def load(self, url: str) -> bool:
        """Show `url` (https, public). False if it is not allowed."""
        if not navigation_allowed("https://x.invalid/", url, free=True):
            return False
        self.view.load(QUrl(themed(url)))
        return True

    def shutdown(self) -> None:
        self.view.setPage(None)
        self.page.deleteLater()
