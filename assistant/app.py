"""Windowed assistant: the floating Nova overlay + the always-listening voice thread. One instance at a time; launching
again just brings the existing overlay back."""
import queue
import signal
import subprocess
import sys
import threading
import time

import numpy as np

import instance
from assistant.actions import Actions
from assistant.apps import AppIndex
from assistant.core import Assistant
from assistant import log
from assistant.listener import STALE_AUDIO_S, BargeInDetector, LiveClock, VoiceLoop
from assistant.mic import pick_source
from assistant.stt import ACCURATE_MODEL, FAST_MODEL, BackgroundStt, LocalStt, personal_names
from assistant.tts import Speaker
from core.transcribe import RATE, capture_cmd
from core.vad import VadSegmenter, make_vad

INSTANCE_NAME = f"nova-assistant-{instance.NAME}"


_models = {}                          # speech models take seconds to load: load once, even if listening is toggled
_speaker_cache = []
LEVEL_EVERY_S = 0.07
READ_BYTES = 4096
MAX_BACKLOG = 6                       # segments waiting to be transcribed; when the transcriber falls behind the oldest are dropped
VAD_END_SILENCE_S, VAD_MAX_SEGMENT_S = 0.6, 12


def saved_mic() -> str:
    """The input chosen in Settings → Microphone ("" = the built-in one). Never raises: no database just means the default."""
    try:
        from core.db import Database
        from core.settings import Settings
        return Settings(Database()).get("mic_source")
    except Exception:                                         # noqa: BLE001
        return ""


def shared_stt():
    """(fast, accurate): the quick model is ready at once; the accurate (medium) one loads in the background and is used as soon as it is."""
    if "stt" not in _models:
        names = personal_names()
        fast = LocalStt(FAST_MODEL, names=names)
        accurate = fast if ACCURATE_MODEL == FAST_MODEL else BackgroundStt(ACCURATE_MODEL, names=names)
        _models["stt"] = (fast, accurate)
    return _models["stt"]


def shared_speaker():
    if not _speaker_cache:
        _speaker_cache.append(Speaker())
    return _speaker_cache[0]


class VoiceThread(threading.Thread):
    """Reads the microphone until stop(). This thread only listens (microphone -> VAD -> queue, level meter, conversation timeout);
    a second thread transcribes and acts. Splitting them means a slow transcription or a long spoken answer can never make Nova deaf,
    stall the follow-up timer, or hear its own voice. Every step goes to the overlay through `emit` and to the log file."""

    def __init__(self, brain, emit, say=None):
        super().__init__(daemon=True, name="nova-voice")
        self._brain, self._emit_raw, self._say = brain, emit, say
        self._stop_event, self._proc = threading.Event(), None

    def _emit(self, kind: str, text: str) -> None:
        """Report to the overlay. Once stop() was called the window may already be gone (the app is quitting): then say nothing."""
        if self._stop_event.is_set():
            return
        try:
            self._emit_raw(kind, text)
        except (RuntimeError, TypeError):                            # Qt: "Signal source has been deleted"
            if not self._stop_event.is_set():
                raise

    def stop(self) -> None:
        self._stop_event.set()
        if self._proc:
            self._proc.terminate()

    def interrupt(self) -> None:
        """Silence Nova now (the mic button, Esc, or the user talking over her)."""
        loop = getattr(self, "_loop", None)
        if loop is not None:
            loop.interrupt()
        else:
            shared_speaker().stop()

    def run(self) -> None:
        logger = log.setup_logging()
        try:
            self._listen(logger)
        except Exception:                                            # noqa: BLE001 — never die silently: say why, and log it
            logger.exception("voice thread crashed")
            self._emit("failed", "Voice stopped unexpectedly — see assistant.log")

    def _start_models(self, logger):
        try:
            return shared_stt()
        except ImportError:
            logger.error("faster-whisper is not installed")
            self._emit("failed", "Install faster-whisper (see start-assistant.sh)")
        except Exception as e:                                       # model download/load failures (offline first run)
            logger.exception("speech model unavailable")
            self._emit("failed", f"Speech model unavailable: {e}"[:120])
        return None

    def _listen(self, logger) -> None:
        models = self._start_models(logger)
        if models is None:
            return
        fast, accurate = models
        speaker = self._say or shared_speaker().speak
        source, why = pick_source(chosen=saved_mic())
        logger.info("listening: mic=%s (%s); stt=%s/%s; voice=%s", source, why, fast.model_name, accurate.model_name, shared_speaker().engine)
        try:
            self._proc = subprocess.Popen(capture_cmd(source, denoise=True), stdout=subprocess.PIPE,
                                          stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL)
        except OSError:
            logger.error("ffmpeg is not available")
            self._emit("failed", "ffmpeg is not available")
            return
        loop = self._loop = VoiceLoop(self._brain, fast, say=speaker, emit=self._emit, refine=None if accurate is fast else accurate, stop_speech=shared_speaker().stop, pause_speech=shared_speaker().pause, resume_speech=shared_speaker().resume, is_playing=lambda: shared_speaker().playing,
                         trust=getattr(self._brain, "trusts", None), doubt=getattr(self._brain, "doubts", None),
                         expecting=getattr(self._brain, "expecting", None))
        backlog = queue.Queue(maxsize=MAX_BACKLOG)
        worker = threading.Thread(target=self._transcribe, args=(loop, backlog, logger), daemon=True, name="nova-stt")
        worker.start()
        seg = VadSegmenter(make_vad()[0], end_silence=VAD_END_SILENCE_S, max_s=VAD_MAX_SEGMENT_S)
        self._emit("idle", "")
        last_level = 0.0
        barge_in, live = BargeInDetector(), LiveClock()
        while not self._stop_event.is_set() and (chunk := self._proc.stdout.read(READ_BYTES)):
            loop.tick()
            segments = list(seg.feed(chunk))
            now = time.monotonic()
            samples = np.frombuffer(chunk, dtype="<i2").astype(np.float32) / 32768.0
            level = float(np.sqrt(np.mean(samples * samples))) if len(samples) else 0.0
            behind = live.feed(len(chunk) / 2 / RATE)
            if behind > STALE_AUDIO_S:                              # catching up on old audio: it is history, not someone talking now
                barge_in.reset()
            elif barge_in.feed(level, seg.prob, len(chunk) / 2 / RATE, loop.speaking and not loop.paused):    # something started over Nova
                loop.pause()                                        # freeze her now; whether it was her name is decided on clean audio below
            if (loop.awake or seg.speaking) and now - last_level > LEVEL_EVERY_S:
                last_level = now
                self._emit("level", f"{seg.prob:.2f}")               # drives the orb while the user talks
            for pcm in segments:
                started = now - len(pcm) / 2 / RATE
                if loop.paused:                                      # she is frozen: this was recorded in silence, so it is clean
                    if loop.heard_her_name(pcm):
                        loop.interrupt()                             # "Nova …": she stays quiet and the request is processed normally
                        self._enqueue(backlog, (started, pcm), logger)
                    else:
                        loop.resume()                                # a conversation or noise: she carries on from the same word
                        barge_in.reset()
                    continue
                if loop.is_echo(started, now):                       # Nova hearing its own voice
                    continue
                self._enqueue(backlog, (started, pcm), logger)
        backlog.put(None)
        if not self._stop_event.is_set():
            logger.error("microphone stream ended")
            self._emit("failed", "Microphone stopped")

    @staticmethod
    def _enqueue(backlog, item, logger) -> None:
        while True:
            try:
                backlog.put_nowait(item)
                return
            except queue.Full:
                try:
                    backlog.get_nowait()                             # transcriber is behind: the oldest speech is the least useful
                    logger.warning("transcriber is behind; dropped the oldest waiting speech")
                except queue.Empty:
                    pass

    def _transcribe(self, loop, backlog, logger) -> None:
        while (item := backlog.get()) is not None:
            started, pcm = item
            try:
                loop.on_segment(pcm, started)
            except Exception:                                        # noqa: BLE001 — one bad segment must never kill listening
                logger.exception("segment failed")
                self._emit("error", "Something went wrong — see assistant.log")


def run_gui(argv=None) -> int:
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication
    from assistant.service import AssistantService
    from core.kwin import Stealth
    import tray

    app = QApplication(argv or sys.argv)
    app.setApplicationName("NOVA")
    app.setDesktopFileName("nova")                  # the KWin script recognises NOVA windows by this id
    app.setWindowIcon(tray.app_icon())
    if instance.send("show", INSTANCE_NAME):
        return 0
    stealth = None
    if not instance.send("ping", instance.NAME):    # no main NOVA running, so nothing else keeps the overlay pinned on top
        stealth = Stealth()
        stealth.enable()

    from assistant.llm import default_answerer
    service = AssistantService(auto_hide=False, answerer=default_answerer())     # standalone: the window stays visible
    service.overlay.quit_requested.connect(app.quit)
    server = instance.listen({"show": service.overlay.show_called}, INSTANCE_NAME)
    for sig in (signal.SIGINT, signal.SIGTERM):          # Ctrl+C / kill must still release the KWin pin
        signal.signal(sig, lambda *_: app.quit())
    wake_python = QTimer()                                # lets Python run its signal handlers while Qt's loop is busy
    wake_python.start(300)
    wake_python.timeout.connect(lambda: None)
    app.aboutToQuit.connect(service.stop)
    if stealth:
        app.aboutToQuit.connect(stealth.disable)
    service.overlay.show_called()
    service.start()
    code = app.exec()
    del server
    return code
