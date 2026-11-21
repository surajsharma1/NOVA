"""One object that owns the assistant inside a Qt app: the brain, the Siri-style overlay and the always-listening voice thread.
Used by the main NOVA app (overlay hidden until called) and by the standalone launcher (overlay always shown)."""
import threading

from PySide6.QtCore import QObject, QTimer, Signal

from assistant import log
from assistant.actions import Actions, Result
from assistant.apps import AppIndex
from assistant.app import VoiceThread
from assistant.core import Assistant
from assistant.brain import build_brain
from assistant.overlay import AssistantOverlay
from core.kwin import AssistantPin


WARM_UP_MS = 15000


class AssistantService(QObject):
    show_nova = Signal()          # "open Nova": emitted from the voice thread, delivered on the GUI thread
    hide_nova = Signal()
    page_requested = Signal(str)  # "show this page in the tab under the conversation" (from any thread)

    def __init__(self, window=None, auto_hide: bool = True, say=None, answerer=None, parent=None, webapps=None, webapp_host=None):
        super().__init__(parent)
        self._say, self._voice, self._lock = say, None, threading.Lock()
        if window is not None:
            self.show_nova.connect(window.show_window)
            self.hide_nova.connect(window.hide)
        self.brain = build_brain(answerer, show_nova=self.show_nova.emit, hide_nova=self.hide_nova.emit, webapps=webapps, webapp_host=webapp_host, show_panel=self.page_requested.emit)
        self.overlay = AssistantOverlay(auto_hide=auto_hide)
        self._pin = AssistantPin()
        self.overlay.typed.connect(self._run_typed)
        self.page_requested.connect(self.overlay.show_page)
        QTimer.singleShot(WARM_UP_MS, self.overlay.prepare_tab)      # the first search must not wait for a browser engine to start
        self.overlay.stop_requested.connect(self._stop_talking)

    @property
    def listening(self) -> bool:
        return self._voice is not None and self._voice.is_alive()

    def start(self) -> None:
        """Start (or restart) listening for "Hey Nova"."""
        with self._lock:
            if self.listening:
                return
            self._pin.enable()                        # right side, above everything, on every desktop — before the window first appears
            kwargs = {"say": self._say} if self._say else {}
            self._voice = VoiceThread(self.brain, self.overlay.event.emit, **kwargs)
            self._voice.start()

    def stop(self) -> None:
        """Stop listening: the microphone is released immediately."""
        with self._lock:
            voice, self._voice = self._voice, None
        if voice:
            voice.stop()
        self._pin.disable()
        self.overlay.shutdown()
        if self.overlay.auto_hide:
            self.overlay.hide()

    def set_listening(self, on: bool) -> None:
        self.start() if on else self.stop()

    def _stop_talking(self) -> None:
        """The mic button or Esc: Nova stops speaking at once."""
        if self._voice is not None:
            self._voice.interrupt()

    def _run_typed(self, text: str) -> None:
        self.overlay.event.emit("heard", text)
        def work():
            try:
                result = self.brain.handle(text)
            except Exception:                                          # noqa: BLE001
                log.get().exception("typed command %r failed", text)
                result = Result(False, "Sorry, something went wrong on my side")
            log.get().info("typed %r -> %s %r", text, "ok" if result.ok else "FAILED", result.say)
            self.overlay.event.emit("reply" if result.ok else "error", result.say)
            self.overlay.event.emit("listening", "")
        threading.Thread(target=work, daemon=True).start()     # an action may take a moment; never freeze the window
