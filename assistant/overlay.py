"""The floating Nova window (Siri-style): a transparent, always-on-top window hosting assistant/ui/overlay.html — an animated orb in
NOVA's own palette plus the conversation. Its title is ASSISTANT_TITLE, which core.kwin.AssistantPin recognises: it keeps the window on
the right of the screen, above everything and on every desktop.

Python tells the page what is happening (`nova.set / turn / level`); the page asks Python for things with one console line
`@@nova-cmd {json}` (`typed`, `close`, `size`, `drag`). The page may only ever show our own file: every navigation is refused."""
import json
from collections import deque
from pathlib import Path

from PySide6.QtCore import QEasingCurve, QObject, QTimer, QUrl, QVariantAnimation, Qt, Signal
from PySide6.QtGui import QColor, QGuiApplication
from PySide6.QtWidgets import QVBoxLayout, QWidget

from assistant.globalkey import EscapeGrab
from core.kwin import ASSISTANT_TITLE

UI_FILE = Path(__file__).resolve().parent / "ui" / "overlay.html"
# One card that follows its content. It is BASE_WIDTH for a short answer, WIDE_WIDTH for a long one and up to TAB_WIDTH while a page is open
# (always inside the screen). PAD is the transparent margin round the card: the page uses the same value, so the page area under the answer lines up
# with its edges exactly, and the card's shadow fits inside it instead of being cut off by the window edge.
BASE_WIDTH, WIDE_WIDTH, TAB_WIDTH = 460, 580, 840
START_HEIGHT, MIN_HEIGHT, MAX_HEIGHT, MIN_TAB_HEIGHT = 82, 60, 700, 200
PAD, SCREEN_MARGIN, TAB_MS = 12, 24, 260
FAILED_HIDE_MS = 10000       # "Voice is off" is shown this long. (An open conversation has no timer at all: it stays until it is closed.)
BUSY_HIDE_MS = 600000        # thinking/speaking: only a safety net for a voice thread that died silently (it reports a crash itself); never closes on a slow answer
FADE_MS = 300
MAX_TYPED_CHARS = 500
KEEP_TURNS = 12
CMD_PREFIX = "@@nova-cmd "


def parse_console_command(message: str):
    """`@@nova-cmd {"name": "size", "h": 300}` -> ("size", {"h": "300"}); anything else the page logs is ignored (None)."""
    if not message.startswith(CMD_PREFIX):
        return None
    try:
        data = json.loads(message[len(CMD_PREFIX):])
        name = data.pop("name")
    except (ValueError, KeyError, AttributeError, TypeError):
        return None
    if not isinstance(name, str):
        return None
    return name, {str(k): str(v) for k, v in data.items()}


class WebPanel(QObject):
    """QWebEngineView + a page that only ever shows our own file. Everything the page asks for arrives as command(name, params)."""
    command = Signal(str, dict)

    def __init__(self, parent=None):
        super().__init__(parent)
        from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineSettings
        from PySide6.QtWebEngineWidgets import QWebEngineView
        panel = self

        class Page(QWebEnginePage):
            def acceptNavigationRequest(self, url, nav_type, is_main_frame):
                return not panel._loaded                  # our own file once; every other navigation is refused

            def javaScriptConsoleMessage(self, level, message, line, source):
                panel.handle_console(message)

        self._loaded, self._pending, self._started, self._discarded = False, [], False, False
        self.view = QWebEngineView()
        self._page = Page(self.view)
        self._page.setBackgroundColor(QColor(0, 0, 0, 0))
        self.view.setPage(self._page)
        self.view.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.view.setStyleSheet("background: transparent;")
        self.view.setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)
        s = self._page.settings()
        s.setAttribute(QWebEngineSettings.WebAttribute.JavascriptCanOpenWindows, False)
        s.setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessRemoteUrls, False)
        s.setAttribute(QWebEngineSettings.WebAttribute.WebGLEnabled, True)
        self._page.loadFinished.connect(self._on_loaded)

    def start(self) -> None:
        """Load the page (first call) or bring it back after `discard()`. Nothing is loaded until the window is first needed."""
        from PySide6.QtWebEngineCore import QWebEnginePage
        if not self._started:
            self._started = True
            self.view.load(QUrl.fromLocalFile(str(UI_FILE)))
        elif self._discarded:
            self._discarded = False
            self._page.setLifecycleState(QWebEnginePage.LifecycleState.Active)       # reloads it

    def discard(self) -> None:
        """The window is hidden: free the page's memory (the next `start()` loads it again, in well under a second)."""
        from PySide6.QtWebEngineCore import QWebEnginePage
        if self._started and not self._discarded:
            self._discarded, self._loaded, self._pending = True, False, []
            self._page.setLifecycleState(QWebEnginePage.LifecycleState.Discarded)

    def handle_console(self, message: str) -> None:
        parsed = parse_console_command(message)
        if parsed:
            self.command.emit(*parsed)

    def _on_loaded(self, ok: bool) -> None:
        self._loaded = True
        pending, self._pending = self._pending, []
        for js in pending:
            self._page.runJavaScript(js)

    def run(self, js: str) -> None:
        if not self._started or self._discarded:
            return                                           # nothing is on screen: there is nobody to tell
        self._page.runJavaScript(js) if self._loaded else self._pending.append(js)


class AssistantOverlay(QWidget):
    event = Signal(str, str)        # (kind, text): safe to emit from the voice thread
    typed = Signal(str)             # a command typed into the page's box
    quit_requested = Signal()
    page_requested = Signal(str)    # show this page in the tab under the conversation (thread-safe)
    stop_requested = Signal()       # the mic button / Esc: silence Nova immediately (then close the window in Siri mode)

    def __init__(self, auto_hide: bool = False, panel=None, tab_factory=None):
        """auto_hide: Siri-style — invisible until Nova is called, gone shortly after the conversation ends."""
        super().__init__(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.Tool)
        self.setWindowTitle(ASSISTANT_TITLE)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.auto_hide, self.state, self.turns = auto_hide, "loading", deque(maxlen=KEEP_TURNS)
        self._panel = panel or WebPanel(self)
        if not auto_hide and hasattr(self._panel, "start"):
            self._panel.start()                               # stand-alone: the window is always on screen
        if hasattr(self._panel, "view"):
            layout = QVBoxLayout(self)
            layout.setContentsMargins(0, 0, 0, 0)
            layout.setSpacing(0)                              # Qt's default 6 px would leave a gap between the card and the page under it
            layout.addWidget(self._panel.view)
        self._layout = layout if hasattr(self._panel, "view") else None
        self._tab, self._tab_box, self._tab_factory, self._html_h, self._tab_h = None, None, tab_factory, START_HEIGHT, 0
        self._content_w = BASE_WIDTH
        self._anim = QVariantAnimation(self)
        self._esc = EscapeGrab(self)                          # Esc closes the island from any app while it is on screen (released again as it goes)
        self._esc.pressed.connect(lambda: self._on_command("close", {}))
        self._anim.setDuration(TAB_MS)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._anim.valueChanged.connect(self._on_tab_height)
        self._anim.finished.connect(self._after_tab_animation)
        self.setFixedSize(BASE_WIDTH, START_HEIGHT)
        self._panel.command.connect(self._on_command)
        self.page_requested.connect(self.show_page)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._settle)
        self.event.connect(self.on_event)

    # ---- page -> python ----
    def _on_command(self, name: str, params: dict) -> None:
        if name == "typed":
            text = params.get("text", "").strip()[:MAX_TYPED_CHARS]
            if text:
                self.typed.emit(text)
        elif name == "close":
            self.stop_requested.emit()
            self.dismiss() if self.auto_hide else self.quit_requested.emit()
        elif name == "size":
            try:
                self._html_h = max(MIN_HEIGHT, min(self._max_height(), int(float(params.get("h", START_HEIGHT)))))
            except ValueError:
                return
            try:                                              # the width the content wants; an unusable one keeps the current width
                self._content_w = max(BASE_WIDTH, min(WIDE_WIDTH, int(float(params.get("w", self._content_w)))))
            except ValueError:
                pass
            self._relayout()
        elif name == "drag" and self.windowHandle():
            self.windowHandle().startSystemMove()

    # ---- the browser tab under the conversation ----
    def _area(self):
        """The part of the screen windows may use (None when there is no screen, e.g. while testing headless)."""
        screen = self.screen() or QGuiApplication.primaryScreen()
        return screen.availableGeometry() if screen else None

    def _max_height(self) -> int:
        area = self._area()
        return MAX_HEIGHT if area is None else max(MIN_HEIGHT, min(MAX_HEIGHT, area.height() - 2 * SCREEN_MARGIN))

    def _tab_width(self) -> int:
        area = self._area()
        return TAB_WIDTH if area is None else max(BASE_WIDTH, min(TAB_WIDTH, area.width() - 2 * SCREEN_MARGIN))

    def tab_target(self) -> int:
        """How tall the page area opens: as tall as PANEL_HEIGHT, but never more than the screen leaves room for under the answer."""
        from assistant.panel import PANEL_HEIGHT
        area = self._area()
        room = PANEL_HEIGHT if area is None else area.height() - self._html_h - PAD - SCREEN_MARGIN
        return max(MIN_TAB_HEIGHT, min(PANEL_HEIGHT, room))

    def _window_width(self) -> int:
        """The width the content asks for, growing toward the page width as the page area opens (so the two animate together)."""
        target = self.tab_target()
        progress = min(1.0, self._tab_h / target) if target else 0.0
        return round(self._content_w + max(0, self._tab_width() - self._content_w) * progress)

    def _relayout(self) -> None:
        """Window = the conversation card on top + (while open) the page area flush under it, both as wide as the window allows."""
        if self._layout is not None and hasattr(self._panel, "view"):
            self._panel.view.setFixedHeight(self._html_h)
        opened = self._tab_h > 0
        if self._tab is not None:
            self._tab.widget.setFixedHeight(max(0, self._tab_h))
        if self._tab_box is not None:
            self._tab_box.setFixedHeight(self._tab_h + PAD if opened else 0)
        self.setFixedSize(self._window_width(), self._html_h + (self._tab_h + PAD if opened else 0))

    def _ensure_tab(self):
        if self._tab is None:
            if self._tab_factory is None:
                from assistant.panel import PageTab
                from core.db import default_path
                self._tab_factory = lambda: PageTab(default_path().parent)
            self._tab = self._tab_factory()
            self._tab.closed.connect(self.close_page)
            if self._layout is not None:                      # the page sits in a transparent frame with the card's own side and bottom margin
                self._tab_box = QWidget()
                inset = QVBoxLayout(self._tab_box)
                inset.setContentsMargins(PAD, 0, PAD, PAD)
                inset.addWidget(self._tab.widget)
                self._layout.addWidget(self._tab_box)
                self._tab_box.hide()
        return self._tab

    def _show_tab(self, visible: bool) -> None:
        if self._tab is None:
            return
        if self._tab_box is not None:
            self._tab_box.setVisible(visible)
        self._tab.widget.setVisible(visible)

    def prepare_tab(self) -> None:
        """Create the (hidden) browser tab ahead of time: its first start-up takes a few seconds, which the first search should not have to wait for."""
        self._ensure_tab()
        self._show_tab(False)

    def shutdown(self) -> None:
        self._esc.release()
        if self._tab is not None and hasattr(self._tab, "shutdown"):
            self._tab.shutdown()

    def tab_open(self) -> bool:
        return self._tab is not None and self._tab_h > 0

    def show_page(self, url: str) -> None:
        """Open `url` in the page area under the conversation (and make sure the window is showing)."""
        tab = self._ensure_tab()
        if not tab.load(url):
            return
        self.show_called()
        self._timer.stop()
        self._animate_tab(self.tab_target())

    def close_page(self) -> None:
        if self._tab is not None and self._tab_h > 0:
            self._animate_tab(0)

    def _animate_tab(self, target: int) -> None:
        if self._tab is not None and target > 0:
            self._show_tab(True)
            self._js("joined", True)                          # the card squares its bottom corners and drops its bottom margin: one piece with the page
        self._anim.stop()
        self._anim.setStartValue(float(self._tab_h))
        self._anim.setEndValue(float(target))
        self._anim.start()

    def _on_tab_height(self, value) -> None:
        self._tab_h = int(value)
        self._relayout()

    def _after_tab_animation(self) -> None:
        if self._tab is not None and self._tab_h <= 0:
            self._show_tab(False)
            self._tab_h = 0
            self._js("joined", False)
            self._relayout()

    # ---- python -> page ----
    def _js(self, call: str, *args) -> None:
        self._panel.run(f"nova.{call}({', '.join(json.dumps(a) for a in args)});")

    def _set(self, state: str, label: str = "") -> None:
        self.state = state
        self._js("set", state, label) if label else self._js("set", state)

    def _turn(self, role: str, text: str) -> None:
        self.turns.append((role, text))
        self._js("turn", role, text)

    # ---- visibility ----
    def show_called(self) -> None:
        """Appear (Nova was called)."""
        if not self.isVisible():
            self.turns.clear()
            if hasattr(self._panel, "start"):
                self._panel.start()
            self._js("clear")
            self.show()
            self._js("show")
            self._js("limits", self._max_height())            # long answers may use the height the screen allows
        if self.auto_hide:
            self._esc.grab()
        self.raise_()

    def dismiss(self) -> None:
        """Fade out and hide; the next call starts a fresh conversation."""
        self._timer.stop()
        self._esc.release()                                   # Esc goes back to the other apps at once
        if not self.isVisible():
            return
        if self._tab is not None:
            self._tab_h = 0
            self._show_tab(False)
            self._js("joined", False)
            self._relayout()
        self._js("hide")
        QTimer.singleShot(FADE_MS, self._really_hide)

    def _really_hide(self) -> None:
        self._esc.release()
        self.hide()
        self._set("idle")
        if self.auto_hide:                                    # in the main app she is gone from the screen: her page and the results tab are freed
            if hasattr(self._panel, "discard"):
                self._panel.discard()
            if self._tab is not None and hasattr(self._tab, "discard"):
                self._tab.discard()

    def _arm(self, ms: int) -> None:
        if self.auto_hide:
            self._timer.start(ms)

    def _settle(self) -> None:
        """The hide timer ran out."""
        if self.state in ("thinking", "speaking"):           # she is working: never close under her. The voice side ends the conversation when it is over
            self._arm(BUSY_HIDE_MS)
        elif self.tab_open():
            self._set("idle")
        elif self.auto_hide:
            self.dismiss()
        else:
            self._set("idle")

    # ---- events from the assistant ----
    def on_event(self, kind: str, text: str) -> None:
        if kind == "level":
            try:
                self._js("level", float(text))
            except ValueError:
                pass
        elif kind == "ignored":
            return                                           # speech not meant for Nova is never shown (or kept)
        elif kind in ("loading", "idle"):
            self._set(kind)
        elif kind == "end":
            if self.tab_open() and text != "explicit":       # silence while the user reads what was found: the window stays until they close it (an explicit close closes it)
                self._set("idle")
            else:
                self.dismiss() if self.auto_hide else self._set("idle")
        else:
            self._conversation_event(kind, text)

    def _conversation_event(self, kind: str, text: str) -> None:
        if kind == "working" and self.auto_hide and not self.isVisible():
            return                                           # progress is only shown inside a conversation that is already on screen
        if self.auto_hide:
            self.show_called()
        if kind == "wake" or kind == "listening":
            self._set("listening")
            self._timer.stop()                               # an open conversation never closes by itself: only "Nova close", the mic button or Esc end it
        elif kind == "working":                              # Nova is hearing / understanding: show it, so the wait is never a blank bar
            self._set("thinking", text)
            self._arm(BUSY_HIDE_MS)
        elif kind == "heard":
            self.close_page()                                # a new request replaces the previous exchange, tab included
            self._turn("you", text)
            self._set("thinking")
            self._arm(BUSY_HIDE_MS)
        elif kind == "greet":                                # Nova speaks first: "Good evening. What can I do for you?"
            self._turn("nova", text)
            self._set("speaking")
            self._arm(BUSY_HIDE_MS)
        elif kind == "reply":
            self._turn("nova", text)
            self._set("speaking")
            self._arm(BUSY_HIDE_MS)
        elif kind == "error":
            self._turn("err", text)
            self._set("error")
            self._arm(BUSY_HIDE_MS)
        elif kind == "failed":
            self._set("failed", text[:60])
            self._arm(FAILED_HIDE_MS)

    # ---- keep the window usable ----
    def keyPressEvent(self, e):
        if e.key() == Qt.Key.Key_Escape:
            self._on_command("close", {})
        super().keyPressEvent(e)
