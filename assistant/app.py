"""Windowed assistant: the floating Nova overlay + the always-listening voice thread. One instance at a time; launching
again just brings the existing overlay back."""
import functools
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
from assistant.kws import KeywordSpotter, RollingSpotter
from assistant.listener import STALE_AUDIO_S, BargeInDetector, LiveClock, VoiceLoop, end_silence_for
from assistant.mic import CLEAN_MIC, denoise_enabled, echo_cancel_ready, pick_source
from assistant.stt import ACCURATE_MODEL, FAST_MODEL, BackgroundStt, LazyStt, LocalStt, personal_names
from assistant.tts import Speaker
from core.transcribe import RATE, capture_cmd
from core.vad import VadSegmenter, make_vad

INSTANCE_NAME = f"nova-assistant-{instance.NAME}"


NO_BIG_MODEL = ("off", "none", "0")             # NOVA_STT_MODEL=off: never load the big model; the small one hears everything
_models = {}                          # speech models take seconds to load: load once, even if listening is toggled
_speaker_cache = []
LEVEL_EVERY_S = 0.07
READ_BYTES = 4096
MAX_BACKLOG = 6                       # segments waiting to be transcribed; when the transcriber falls behind the oldest are dropped
VAD_MAX_SEGMENT_S = 12
# Far-field hearing: a voice from across the room is quiet, so the speech detector opens on a fainter voice, and a single short "Nova" (about 0.3 s of speech) still counts.
VAD_ON, VAD_OFF, VAD_ONSET_S, VAD_MIN_SPEECH_S = 0.35, 0.25, 0.1, 0.25
ROLLING_VOICE = 0.2                   # the name is only listened for in the raw stream while the speech detector has at least this much faith in the last few seconds
PARTIAL_EVERY_S, PARTIAL_MIN_S, PARTIAL_MAX_S = 0.9, 1.0, 9.0   # speech so far is read every ~1 s, from 1 s of speech up to the length of a command


from assistant import languages, voiceprint


def saved_mic() -> str:
    """The input chosen in Settings → Microphone ("" = the built-in one). Never raises: no database just means the default."""
    try:
        from core.db import Database
        from core.settings import Settings
        return Settings(Database()).get("mic_source")
    except Exception:                                         # noqa: BLE001
        return ""


def shared_stt():
    """(fast, accurate): the quick model is ready at once; the accurate one loads in the background the first time it is needed, is used once loaded, and is released after a while unused."""
    if "stt" not in _models:
        names = personal_names()
        langs = languages.saved()
        fast = LazyStt(FAST_MODEL, names=names)                 # loads when the wake phrase is heard, not at start-up
        accurate = fast if ACCURATE_MODEL in (FAST_MODEL, *NO_BIG_MODEL) else BackgroundStt(ACCURATE_MODEL, names=names, lazy=True, loader=functools.partial(LocalStt, multilingual=True, languages=langs))   # multilingual: Hindi in, English out
        _models["stt"] = (fast, accurate)
    return _models["stt"]


def shared_speaker():
    if not _speaker_cache:
        _speaker_cache.append(Speaker())
    return _speaker_cache[0]


def trim_memory() -> None:
    """Hand freed memory back to the system (glibc keeps it otherwise, so the process would stay as big as it ever was)."""
    from core.memory import trim
    trim()


def models_loaded() -> bool:
    """Is any of the heavy parts (speech models, voice, Nova model, translator) in memory right now?"""
    from assistant import gemma
    stt = _models.get("stt", ())
    return (any(getattr(m, "loaded", False) for m in stt) or any(getattr(s, "_voice", None) is not None for s in _speaker_cache)
            or any(b._gen is not None and not b._injected for b in list(gemma._brains)))


def release_models() -> None:
    """The conversation is over: free the speech models, the voice, the Nova model and the translator. Only the wake-word detector stays; the next
    conversation loads what it needs again."""
    from assistant import gemma, translate
    for model in _models.get("stt", ()):
        close = getattr(model, "close", None)
        if close is not None:
            close()
    for speaker in _speaker_cache:
        speaker.close()
    gemma.release_all()
    translate.release()
    trim_memory()
    time.sleep(3)                                          # a model still referenced by a call that was finishing is freed a moment later: hand that back too
    trim_memory()
    log.get().info("models released: only the wake-word detector is left running")


class VoiceThread(threading.Thread):
    """Reads the microphone until stop(). This thread only listens (microphone -> VAD -> queue, level meter, conversation timeout);
    a second thread transcribes and acts. Splitting them means a slow transcription or a long spoken answer can never make Nova deaf,
    stall the follow-up timer, or hear its own voice. Every step goes to the overlay through `emit` and to the log file."""

    def __init__(self, brain, emit, say=None, idle_close=None):
        super().__init__(daemon=True, name="nova-voice")
        self._brain, self._emit_raw, self._say, self._idle_close = brain, emit, say, idle_close
        self._stop_event, self._proc = threading.Event(), None
        self._wake_pending = False            # the shortcut was pressed while the speech models were still loading
        self._transcribing = 0                # segments being transcribed right now (the models are in use: they must not be released under them)
        self._count = threading.Lock()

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

    def wake(self) -> bool:
        """The keyboard shortcut: start a conversation without saying "Hey Nova". False while the voice loop is still starting up."""
        loop = getattr(self, "_loop", None)
        if loop is None:
            self._wake_pending = True               # applied the moment the loop exists
            return False
        loop.wake_now()
        return True

    @property
    def busy(self) -> bool:
        """Is she working on a request or speaking right now?"""
        loop = getattr(self, "_loop", None)
        return bool(self._transcribing or (loop is not None and loop.busy))

    def close(self) -> None:
        """The user closed the window (mic button, Esc): silence Nova and end the conversation behind it."""
        loop = getattr(self, "_loop", None)
        if loop is not None:
            loop.close_conversation()
        else:
            shared_speaker().stop()

    def interrupt(self) -> None:
        """Silence Nova now (the user talking over her)."""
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
        logger.info("listening: mic=%s (%s); stt=%s/%s (loaded when she is called)", source, why, fast.model_name, accurate.model_name)
        try:
            clean = source == CLEAN_MIC                              # already echo-cancelled, denoised and levelled: more filtering would only blur the voice
            if clean and not echo_cancel_ready():
                logger.info("NOVA Clean Mic is in use but the speakers do not go through it, so music is not cancelled: run tools/enable_echo_cancel.sh")
            self._proc = subprocess.Popen(capture_cmd(source, denoise=denoise_enabled() and not clean), stdout=subprocess.PIPE,
                                          stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL)
        except OSError:
            logger.error("ffmpeg is not available")
            self._emit("failed", "ffmpeg is not available")
            return
        spotter = KeywordSpotter.load()                              # pass 1 of the wake gate; None without its model files: Whisper is the gate then
        logger.info("wake gate: %s", f"keyword model (fires from score {spotter.threshold:.2f})" if spotter else "speech model only (no keyword model installed)")
        gate = voiceprint.VoiceGate.load(voiceprint.wanted())
        logger.info("voice lock: %s", f"only the enrolled voice (from {gate.limit:.2f})" if gate else "off (everyone is heard)")
        loop = self._loop = VoiceLoop(self._brain, fast, say=speaker, emit=self._emit, refine=None if accurate is fast else accurate, stop_speech=shared_speaker().stop, pause_speech=shared_speaker().pause, resume_speech=shared_speaker().resume, is_playing=lambda: shared_speaker().playing,
                         trust=getattr(self._brain, "trusts", None), doubt=getattr(self._brain, "doubts", None),
                         expecting=getattr(self._brain, "expecting", None), early=getattr(self._brain, "early", None), early_cancel=getattr(self._brain, "early_cancel", None), kws=spotter, idle_close=self._idle_close, voice=gate, reply_language=languages.saved_reply())
        backlog = queue.Queue(maxsize=MAX_BACKLOG)
        worker = threading.Thread(target=self._transcribe, args=(loop, backlog, logger), daemon=True, name="nova-stt")
        worker.start()
        partials = queue.Queue(maxsize=1)                    # the latest speech so far; an older one still waiting is simply replaced
        threading.Thread(target=self._partials, args=(loop, partials, backlog, logger), daemon=True, name="nova-stt-partial").start()
        seg = VadSegmenter(make_vad()[0], on=VAD_ON, off=VAD_OFF, onset=VAD_ONSET_S, min_speech=VAD_MIN_SPEECH_S, end_silence=end_silence_for(False), max_s=VAD_MAX_SEGMENT_S)
        self._emit("idle", "")
        if self._wake_pending:
            self._wake_pending = False
            loop.wake_now()
        last_level = last_partial = 0.0
        barge_in, live = BargeInDetector(), LiveClock()
        rolling, voice_at, audio_t = (RollingSpotter(spotter) if spotter else None), -1e9, 0.0
        while not self._stop_event.is_set() and (chunk := self._proc.stdout.read(READ_BYTES)):
            loop.tick()
            seg.end = end_silence_for(loop.awake)                    # more patience for a command than for the wake phrase
            segments = list(seg.feed(chunk))
            now = time.monotonic()
            audio_t += len(chunk) / 2 / RATE
            if rolling is not None:                                  # her name, listened for all the time in the raw stream, whatever the speech detector made of it
                voice_at = audio_t if seg.prob >= ROLLING_VOICE else voice_at
                if loop.awake or loop.busy or loop.paused or loop.speaking:
                    rolling.reset()                                  # she is already listening or talking: nothing to wait for
                elif rolling.feed(chunk, audio_t - voice_at < RollingSpotter.WINDOW_S) and not segments:
                    logger.info("her name heard in the raw stream (score %.2f)", rolling.last_score)
                    seg.adopt(rolling.recent())
            samples = np.frombuffer(chunk, dtype="<i2").astype(np.float32) / 32768.0
            level = float(np.sqrt(np.mean(samples * samples))) if len(samples) else 0.0
            behind = live.feed(len(chunk) / 2 / RATE)
            if behind > STALE_AUDIO_S:                              # catching up on old audio: it is history, not someone talking now
                barge_in.reset()
            elif barge_in.feed(level, seg.prob, len(chunk) / 2 / RATE, loop.speaking and not loop.paused):    # something started over Nova
                loop.pause()                                        # freeze her now; whether it was her name is decided on clean audio below
            if seg.speaking and now - last_partial > PARTIAL_EVERY_S and PARTIAL_MIN_S <= len(seg.snapshot()) / 2 / RATE <= PARTIAL_MAX_S and backlog.empty():
                last_partial = now
                try:
                    partials.put_nowait((seg.snapshot(), loop.seq))
                except queue.Full:
                    pass
            if (loop.awake or seg.speaking) and now - last_level > LEVEL_EVERY_S:
                last_level = now
                self._emit("level", f"{seg.prob:.2f}")               # drives the orb while the user talks
            for pcm in segments:
                started = now - len(pcm) / 2 / RATE
                if loop.paused:                                      # she is frozen: this was recorded in silence, so it is clean
                    if loop.takes_over(pcm):
                        loop.interrupt()                             # said to her (open, or her name): she stays quiet and it is processed as the next input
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

    def _partials(self, loop, partials, backlog, logger) -> None:
        while not self._stop_event.is_set():
            try:
                pcm, token = partials.get(timeout=0.5)
            except queue.Empty:
                continue
            if not backlog.empty():                                  # a finished sentence is waiting: it comes first
                continue
            self._in_use(+1)
            try:
                loop.on_partial(pcm, token)
            except Exception:                                        # noqa: BLE001 — a missed early start only costs a little speed
                logger.exception("partial transcript failed")
            finally:
                self._in_use(-1)

    def _in_use(self, delta: int) -> None:
        with self._count:
            self._transcribing += delta

    def _transcribe(self, loop, backlog, logger) -> None:
        while (item := backlog.get()) is not None:
            started, pcm = item
            self._in_use(+1)
            try:
                loop.on_segment(pcm, started)
            except Exception:                                        # noqa: BLE001 — one bad segment must never kill listening
                logger.exception("segment failed")
                self._emit("error", "Something went wrong — see assistant.log")
            finally:
                self._in_use(-1)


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
    server = instance.listen({"show": service.overlay.show_called, "wake": service.wake}, INSTANCE_NAME)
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
