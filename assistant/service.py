"""One object that owns the assistant inside a Qt app: the brain, the Siri-style overlay and the always-listening voice thread.
Used by the main NOVA app (overlay hidden until called) and by the standalone launcher (overlay always shown)."""
import threading
import time

from PySide6.QtGui import QGuiApplication
from PySide6.QtCore import QObject, QTimer, Signal

from assistant import log
from assistant.actions import Actions, Result
from assistant.apps import AppIndex
from assistant.app import VoiceThread, models_loaded, release_models
from assistant.core import Assistant
from assistant.brain import build_brain
from assistant.lasso import LassoOverlay
from assistant.listen_mode import ALWAYS, MANUAL, idle_close_s, listen_mode
from assistant.overlay import AssistantOverlay
from assistant.screen import screen_info
from core.kwin import AssistantPin
from core.memory import trim


TRIM_EVERY_S = 60.0                                     # while idle, freed memory is returned to the system this often
REAP_EVERY_MS, QUIET_BEFORE_RELEASE_S = 10000, 30.0    # models left loaded with nobody talking to her (a false wake-up) are freed after this long
REMINDER_CHECK_MS = 15000        # how often spoken reminders are checked for being due
RELEASE_DELAY_MS, RELEASE_RETRY_MS, RELEASE_TRIES = 1500, 1000, 30      # after a conversation ends: let her finish speaking, then free the microphone


class AssistantService(QObject):
    show_nova = Signal()          # "open Nova": emitted from the voice thread, delivered on the GUI thread
    hide_nova = Signal()
    page_requested = Signal(str)  # "show this page in the tab under the conversation" (from any thread)

    _trimmed_at = 0.0

    def __init__(self, window=None, auto_hide: bool = True, say=None, answerer=None, parent=None, webapps=None, webapp_host=None, always: bool = False, sections=None):
        super().__init__(parent)
        self._say, self._voice, self._lock = say, None, threading.Lock()
        self._release_gen = 0
        self._active_at = time.monotonic()                # the last time anything happened in a conversation
        self._always = listen_mode(saved_always=always) == ALWAYS       # False: the microphone is only open during a conversation (see assistant.listen_mode)
        if window is not None:
            self.show_nova.connect(window.show_window)
            self.hide_nova.connect(window.hide)
        self._screen_info = screen_info()                            # read here, on the GUI thread; the voice thread only reads this copy
        app = QGuiApplication.instance()
        if app is not None:                                           # plugging in or removing a monitor refreshes the copy
            for signal in (app.screenAdded, app.screenRemoved, app.primaryScreenChanged):
                signal.connect(self._refresh_screen_info)
        self.lasso = LassoOverlay()                                  # the ring drawn round what Nova points at ("where is the Save button", "click Save")
        self.brain = build_brain(answerer, show_nova=self.show_nova.emit, hide_nova=self.hide_nova.emit, webapps=webapps, webapp_host=webapp_host, show_panel=self.page_requested.emit,
                                 mark_screen=self.lasso.mark_requested.emit, screen_info=lambda: self._screen_info, sections=sections)
        self.overlay = AssistantOverlay(auto_hide=auto_hide)
        self._pin = AssistantPin()
        self.overlay.typed.connect(self._run_typed)
        self.overlay.event.connect(self._on_event)
        self.page_requested.connect(self.overlay.show_page)
        self.overlay.stop_requested.connect(self._stop_talking)
        self._trimmed_at = 0.0
        self._reap_timer = QTimer(self)
        self._reap_timer.timeout.connect(self._reap)
        self._reap_timer.start(REAP_EVERY_MS)
        self._reminder_timer = QTimer(self)
        self._reminder_timer.timeout.connect(self._check_reminders)
        self._reminder_timer.start(REMINDER_CHECK_MS)

    def wake(self) -> None:
        """The keyboard shortcut (GUI thread): show Nova and start listening for a command right away, with no "Hey Nova". Starts the microphone if it was off."""
        if not self.listening:
            self.start()
        self.overlay.show_called()
        voice = self._voice
        if voice is None or not voice.wake():
            self.overlay.event.emit("loading", "")        # the speech models are still loading: it starts listening the moment they are ready

    def _refresh_screen_info(self, *_args) -> None:
        self._screen_info = screen_info()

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
            self._voice = VoiceThread(self.brain, self.overlay.event.emit, idle_close=self._idle_close, **kwargs)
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

    @property
    def always(self) -> bool:
        return self._always

    def set_always(self, on: bool) -> None:
        """The tray switch: keep the microphone open for "Hey Nova" (True), or open it only when asked (False)."""
        self._always = on
        if on:
            self.start()
        elif self._voice is not None and not self._voice.busy:
            self._release_mic()

    def _idle_close(self):
        return idle_close_s(ALWAYS if self._always else MANUAL)

    def note_activity(self) -> None:
        """Something other than a conversation used the models (a voice preview in Settings): they are kept for QUIET_BEFORE_RELEASE_S more, then freed."""
        self._active_at = time.monotonic()

    def _reap(self) -> None:
        """Free the heavy models when they are loaded but nobody is talking to her: a false wake-up (a TV, a voice that sounded like her name) must not
        leave two gigabytes behind once the conversation never opened."""
        voice = self._voice
        if not models_loaded():
            if time.monotonic() - self._trimmed_at >= TRIM_EVERY_S:      # nothing heavy is loaded: give back whatever is still held
                self._trimmed_at = time.monotonic()
                threading.Thread(target=trim, daemon=True, name="nova-trim").start()
            return
        if time.monotonic() - self._active_at < QUIET_BEFORE_RELEASE_S:
            return
        loop = getattr(voice, "_loop", None)
        if voice is not None and (voice.busy or (loop is not None and loop.awake)):
            return
        log.get().info("models were loaded but nobody is talking to her: releasing them")
        threading.Thread(target=release_models, daemon=True, name="nova-release").start()

    def _on_event(self, kind: str, _text: str) -> None:
        """A conversation ended: once she has finished speaking the heavy models are released (only the wake-word detector keeps running), and in
        on-demand mode the microphone is let go too."""
        if kind not in ("level", "ignored", "idle"):
            self._active_at = time.monotonic()
        if kind == "end":
            QTimer.singleShot(RELEASE_DELAY_MS, self._try_release)
        elif kind in ("listening", "heard", "working", "loading"):
            self._cancel_release()                                         # she was called again: nothing is released under her

    def _cancel_release(self) -> None:
        self._release_gen += 1

    def _try_release(self, attempt: int = 0, generation: int | None = None) -> None:
        generation = self._release_gen if generation is None else generation
        if generation != self._release_gen or self._voice is None:         # a new conversation started meanwhile (or nothing is listening)
            return
        if self._voice.busy and attempt < RELEASE_TRIES:                  # still answering or speaking: look again in a second
            QTimer.singleShot(RELEASE_RETRY_MS, lambda: self._try_release(attempt + 1, generation))
            return
        threading.Thread(target=release_models, daemon=True, name="nova-release").start()      # freeing 2 GB must not freeze the window
        if not self._always:
            self._release_mic()

    def _release_mic(self) -> None:
        """Stop listening (ffmpeg is closed, no audio is read) without touching the window: it hides itself."""
        with self._lock:
            voice, self._voice = self._voice, None
        if voice:
            voice.stop()
            log.get().info("conversation over: microphone released (on-demand mode)")

    def _check_reminders(self) -> None:
        """Show and speak every reminder that has come due ("remind me in ten minutes to call mom")."""
        try:
            due = self.brain.due_reminders()
        except Exception:                                              # noqa: BLE001 — a broken reminder store must never take the assistant down
            log.get().exception("checking reminders failed")
            return
        if not due:
            return
        line = "Reminder: " + ". ".join(due)                           # several at once are read in one go, never over each other
        log.get().info("reminders due: %r", due)
        try:
            self.overlay.event.emit("reply", line)
            self.overlay.event.emit("listening", "")
        except RuntimeError:                                           # the window is already gone (the app is quitting)
            return
        threading.Thread(target=self._speak_line, args=(line,), daemon=True, name="nova-reminder").start()

    def _speak_line(self, line: str) -> None:
        try:
            from assistant.app import shared_speaker
            (self._say or shared_speaker().speak)(line)
        except Exception:                                              # noqa: BLE001 — the text is on screen even if the voice fails
            log.get().exception("speaking a reminder failed")

    def _stop_talking(self) -> None:
        """The mic button or Esc: Nova stops speaking at once and the conversation behind the window ends (nothing she was still working on pops it open again)."""
        if self._voice is not None:
            self._voice.close()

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
