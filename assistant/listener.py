"""The conversation loop: microphone -> local VAD -> local speech-to-text -> wake phrase -> command -> spoken reply.

Siri-style: "Hey Nova" opens a conversation. After every answer Nova keeps listening for FOLLOW_UP_S seconds, so follow-ups need no
wake phrase; silence, or "thanks" / "that's all", closes it. Everything is reported through `emit(kind, text)`:
  wake      Nova was called (no command yet)          heard     the user's request (text)
  reply     answer, text                              error     answer that failed, text
  listening finished answering, waiting for a follow-up                end    conversation over
  ignored   speech that was not for Nova (never shown)"""
import os
import re
import sys
import threading
import time
from collections import deque

from assistant import log
from assistant.greeting import greeting
from assistant.intents import normalize
from assistant.stt import CONFIDENT_LOGPROB, plausible_refinement
from assistant.wake import mentions_nova, strip_wake
from core.transcribe import RATE, normalize as boost

FOLLOW_UP_S = 10
ECHO_TAIL_S = 0.5                  # room reverb after the speaker stops
MAX_COMMAND_WORDS = 40
STALE_AUDIO_S = 0.35              # audio older than this is history: it is never judged as someone talking over Nova now
PAUSE_TIMEOUT_S = 7                 # if no verdict arrives this soon after she was frozen, she carries on
INTERRUPT_MEMORY_S = 8              # after being cut off, a bare "stop" means "stop talking", not "pause the music"
GREETING_COOLDOWN_S = 15            # she does not greet again and again
STOP_WORDS = frozenset({"stop", "quiet", "be quiet", "shut up", "enough", "that's enough", "thats enough", "stop talking", "silence", "hush", "okay stop", "ok stop", "cancel", "pause", "nova stop", "enough nova"})
FILLER_WORDS = frozenset({"can", "could", "would", "will", "you", "please", "uh", "um", "uhh", "umm", "hmm", "hm", "ah", "oh", "er", "erm", "huh", "mm", "mmm", "okay", "ok", "so", "well", "alright", "yeah", "right"})
# What a request to Nova starts with. Said WITHOUT the wake phrase, anything else is side-talk ("I'm going to take a shower") and is ignored.
_REQUEST_START = re.compile(r"^(?:what|what's|whats|who|whom|whose|when|where|why|how|which|can|could|would|will|is|are|am|do|does|did|should|tell|show|give|find|open|close|"
                            r"launch|start|stop|play|pause|resume|set|turn|switch|go|take|send|read|write|search|look|check|list|run|lock|mute|unmute|volume|call|message|"
                            r"text|ping|remind|explain|define|translate|summari[sz]e|calculate|add|remove|delete|create|make|bring|focus|increase|decrease|next|previous|"
                            r"skip|louder|quieter|and|also|then|please|cancel)\b", re.I)


def looks_like_request(text: str) -> bool:
    return "?" in text or bool(_REQUEST_START.match(normalize(text)))
ALWAYS_REFINE = os.environ.get("NOVA_STT_ALWAYS_REFINE") == "1"     # accuracy over speed: always let the big model hear the request
MAX_UNADDRESSED_S = 9              # a segment this long is not transcribed unless Nova is already listening
DISMISS = frozenset({"thanks", "thank you", "thanks nova", "thank you nova", "ok thanks", "okay thanks", "bye", "goodbye", "bye nova",
                     "that's all", "thats all", "that will be all", "never mind", "nevermind", "dismiss", "go away", "stop listening",
                     "i'm done", "im done", "nothing", "no thanks", "no thank you"})


DISMISS_WORDS = frozenset({"thanks", "thank", "you", "bye", "goodbye", "nova", "ok", "okay", "no", "that's", "thats", "that", "will", "be", "all",
                           "never", "mind", "nevermind", "dismiss", "go", "away", "stop", "listening", "i'm", "im", "done", "nothing", "hey", "cancel"})
DISMISS_CORE = frozenset({"thanks", "thank", "bye", "goodbye", "nevermind", "mind", "dismiss", "done", "nothing", "all", "away", "cancel"})


GREETING_WORDS = frozenset({"hello", "hi", "hey", "hiya", "heya", "hola", "howdy", "greetings", "namaste", "good", "morning", "afternoon", "evening", "there",
                            "nova", "okay", "ok", "yo", "sup", "wassup"})
_FAREWELL = re.compile(r"\b(good ?night|goodbye|bye)\b", re.I)


def is_greeting(command: str) -> bool:
    """"hello", "good morning", "hi there": nothing but greeting words (said after the wake phrase)."""
    words = normalize(command).replace(".", " ").split()
    return bool(words) and all(w in GREETING_WORDS for w in words)


def is_dismissal(command: str) -> bool:
    """"thanks", "that's all", "Hey Nova, hey Nova, goodbye, bye bye": only goodbye-words, and at least one real one."""
    n = normalize(command)
    words = n.replace(".", " ").split()
    return bool(words) and (n in DISMISS or (all(w in DISMISS_WORDS for w in words) and any(w in DISMISS_CORE for w in words)))


class BargeInDetector:
    """Decides, chunk by chunk, that someone has started talking OVER Nova. Her own voice reaches the microphone too (echo), and it fades in and
    varies, so a fixed threshold or a one-off calibration would mistake her for the user. Instead the echo level is tracked all the time: it is the
    90th percentile of the last WINDOW_S seconds, leaving out the most recent RECENT_S. Something has started over her only when the present level is
    RATIO times that AND it is speech-like (voice activity) for HOLD_S. Nothing is judged during the first WARMUP_S of a reply."""
    WARMUP_S, WINDOW_S, RECENT_S, HOLD_S, RATIO, MIN_LEVEL, MIN_VOICE = 1.0, 2.0, 0.4, 0.3, 2.0, 0.02, 0.65

    def __init__(self):
        self.reset()

    def reset(self) -> None:
        self._history, self._t, self._held, self._fired = [], 0.0, 0.0, False

    def _echo_level(self) -> float:
        older = sorted(level for t, level in self._history if t <= self._t - self.RECENT_S)
        return older[min(len(older) - 1, int(len(older) * 0.9))] if older else 0.0

    def feed(self, level: float, voice: float, seconds: float, speaking: bool) -> bool:
        """`level` = microphone RMS (0..1) of this chunk, `voice` = voice-activity probability, `seconds` = its length. True once per reply."""
        if not speaking:
            self.reset()
            return False
        self._t += seconds
        self._history.append((self._t, level))
        self._history = [(t, lv) for t, lv in self._history if t >= self._t - self.WINDOW_S - self.RECENT_S]
        if self._fired or self._t < self.WARMUP_S:
            return False
        if voice >= self.MIN_VOICE and level >= max(self.MIN_LEVEL, self._echo_level() * self.RATIO):
            self._held += seconds
        else:
            self._held = max(0.0, self._held - seconds)
        if self._held >= self.HOLD_S:
            self._fired = True
            return True
        return False


class LiveClock:
    """How far behind real time the audio being read is. After the reader was busy (e.g. transcribing), the pipe holds seconds of OLD audio that is
    then read very fast; judging that stale audio as if it were happening now (it contains the user's earlier words) caused false interruptions."""

    def __init__(self, now=time.monotonic):
        self._now, self._t0, self._consumed = now, None, 0.0

    def feed(self, seconds: float) -> float:
        """Account for a chunk of `seconds` of audio; returns the lag in seconds (>0: behind)."""
        t = self._now()
        if self._t0 is None:
            self._t0 = t - seconds
        self._consumed += seconds
        return max(0.0, (t - self._t0) - self._consumed)


def log_event(kind: str, text: str) -> None:
    if kind not in ("ignored", "level"):
        print(f"[{kind}] {text}", file=sys.stderr)


class VoiceLoop:
    """No audio device in here, so the whole conversation logic is testable. Safe to use from three threads: the one that reads the
    microphone (`tick`, `is_echo`), the one that transcribes (`on_segment`) and whoever inspects `awake`.

    `stt` hears everything and decides whether it was meant for Nova; `refine` (optional, a bigger model) re-transcribes only what was,
    unless `trust(command)` says the quick transcription is already good enough to act on."""

    def __init__(self, brain, stt, say=lambda text: None, clock=time.monotonic, emit=log_event, refine=None, trust=None, greeter=None, doubt=None, expecting=None, stop_speech=None, pause_speech=None, resume_speech=None, is_playing=None):
        self._brain, self._stt, self._refine, self._say, self._clock, self._emit = brain, stt, refine, say, clock, emit
        self._trust = trust
        self._doubt = doubt                        # doubt(command) -> True when acting on this transcript would likely fail: ask the big model
        self._expecting = expecting or (lambda: False)   # is Nova waiting for the answer to her own question?
        self._greeter = greeter or (lambda mid: greeting(already_listening=mid))
        self._speaking_since = None               # set while Nova is talking: her own voice must not be heard as the user
        self._stop_speech = stop_speech or (lambda: None)
        self._is_playing = is_playing or (lambda: True)      # is sound actually coming out? (she spends a moment preparing each sentence first)
        self._pause_speech, self._resume_speech = pause_speech or (lambda: None), resume_speech or (lambda: None)
        self._paused_at = None                   # while set, Nova is frozen mid-sentence waiting to learn whether she was addressed
        self._barged, self._interrupted_at, self._last_greeting_at, self._speaking_text = False, -1e9, -1e9, ""
        self._awake_until, self._open, self._busy = 0.0, False, False   # busy: a request is being transcribed/answered/spoken right now
        self._spoke = deque(maxlen=6)             # recent (start, end) intervals in which Nova itself was talking
        self._lock = threading.Lock()

    @property
    def awake(self) -> bool:
        with self._lock:
            return self._clock() < self._awake_until

    @property
    def speaking(self) -> bool:
        """Her voice is audible right now."""
        with self._lock:
            talking = self._speaking_since is not None
        return talking and self._is_playing()

    def recently_interrupted(self, within: float = INTERRUPT_MEMORY_S) -> bool:
        with self._lock:
            return self._clock() - self._interrupted_at <= within

    @property
    def paused(self) -> bool:
        with self._lock:
            return self._paused_at is not None

    def pause(self) -> None:
        """Something started over her: freeze her voice this instant (no echo then) and find out whether it was meant for her."""
        if not self.speaking:
            return
        with self._lock:
            if self._speaking_since is None or self._paused_at is not None:
                return
            self._paused_at = self._clock()
        log.get().info("paused: something started over Nova")
        self._pause_speech()

    def resume(self) -> None:
        """It was not for her (a conversation, a noise): carry on exactly where she stopped."""
        with self._lock:
            if self._paused_at is None:
                return
            self._paused_at = None
        log.get().info("resumed: it was not addressed to Nova")
        self._resume_speech()

    def heard_her_name(self, pcm: bytes) -> bool:
        """Transcribe what was said while she was frozen (clean audio: she was silent) and say whether her name was in it."""
        text = self._stt.transcribe(boost(pcm)).strip()
        log.get().info("while paused heard %d characters; name mentioned: %s", len(text), mentions_nova(text))
        return mentions_nova(text)

    def interrupt(self) -> None:
        """The user said her name over her (or pressed stop): silence her for good. What the user says next is theirs, not her echo."""
        with self._lock:
            was_speaking = self._speaking_since is not None
            self._barged, self._interrupted_at, self._speaking_since, self._paused_at = True, self._clock(), None, None
        if was_speaking:
            log.get().info("interrupted: Nova stopped talking")
        self._stop_speech()

    def _speak(self, text: str) -> None:
        start = self._clock()
        with self._lock:
            self._speaking_since, self._barged, self._speaking_text = start, False, text      # from the first word on, not only once she has finished
        try:
            self._say(text)
        finally:
            with self._lock:
                if not self._barged:                            # if she was cut off, what follows is the user's voice, not her echo
                    self._spoke.append((start, self._clock()))
                self._speaking_since, self._speaking_text = None, ""

    def is_echo(self, start: float, end: float) -> bool:
        """Did this stretch of microphone audio overlap Nova's own voice (plus room reverb)? Then it is Nova hearing itself."""
        with self._lock:
            if self._speaking_since is not None and end > self._speaking_since:      # she is talking right now
                return True
            return any(start < s1 + ECHO_TAIL_S and end > s0 for s0, s1 in self._spoke)

    def _end(self) -> None:
        with self._lock:
            self._awake_until, self._open = 0.0, False
        self._emit("end", "")

    def tick(self) -> None:
        """Call regularly: closes the conversation when nobody has said anything for FOLLOW_UP_S."""
        with self._lock:
            expired = self._open and not self._busy and self._clock() >= self._awake_until
            overdue = self._paused_at is not None and self._clock() - self._paused_at > PAUSE_TIMEOUT_S
        if overdue:                                        # nothing intelligible came of it: do not leave her frozen
            self.resume()
        if expired:
            log.get().info("conversation closed (silence)")
            self._end()

    def on_segment(self, pcm: bytes, started: float = None) -> None:
        """`started` = when the speech began (monotonic clock). Judging the follow-up window by that, not by when transcription got round
        to it, keeps a busy transcriber from making the window expire under a command that was spoken in time. While a request is being
        transcribed, answered and spoken the conversation cannot time out (`_busy`)."""
        try:
            self._process(pcm, self._clock() if started is None else started)
        finally:
            with self._lock:
                self._busy = False

    def _process(self, pcm: bytes, started: float) -> None:
        with self._lock:
            was_awake = started < self._awake_until
            self._busy = was_awake                         # speech inside an open conversation is a request until proven otherwise
        seconds = len(pcm) / 2 / RATE
        if not was_awake and seconds > MAX_UNADDRESSED_S:      # music, a video, a long conversation: nobody says "Hey Nova …" for 10 s
            log.get().info("skipped %.0f s of speech without transcribing it (too long to be a command)", seconds)
            self._emit("ignored", "")
            return
        t0 = self._clock()
        heard = self._stt.transcribe(boost(pcm)).strip()
        stt_ms = round((self._clock() - t0) * 1000)
        if not heard:
            return
        wake_command = strip_wake(heard)
        if wake_command is None and not was_awake:
            log.get().info("ignored speech (%d chars, stt %d ms)%s", len(heard), stt_ms, f": {heard!r}" if log.debug_enabled() else "")
            self._emit("ignored", heard)
            return
        quick = wake_command if wake_command is not None else heard
        with self._lock:
            self._busy = True                              # it is for Nova: hold the conversation open while it is understood
        if (wake_command is None and not self._expecting() and not looks_like_request(quick) and not is_dismissal(quick)
                and not (self.recently_interrupted() and normalize(quick) in STOP_WORDS)):      # room noise in the follow-up window: don't spend 5 s (and risk an invented command) on it
            log.get().info("ignored side-talk during the follow-up window (%d words)", len(quick.split()))
            self._emit("ignored", "")
            return
        confidence = getattr(self._stt, "confidence", None)
        sure = not ALWAYS_REFINE and confidence is not None and confidence >= CONFIDENT_LOGPROB   # the quick model was sure of every word
        if sure and self._doubt and quick and self._doubt(quick):          # …but acting on it would fail (no such app, no such person)
            log.get().info("quick transcript %r would fail (%s): asking the accurate model", quick, "unknown app or contact")
            sure = False
        if self._refine is not None and quick and not sure and not (self._trust and self._trust(quick) and not (self._doubt and self._doubt(quick))):   # it WAS for Nova: transcribe it properly
            t1 = self._clock()
            better = self._refine.transcribe(boost(pcm)).strip()
            if better and not plausible_refinement(heard, better):
                log.get().warning("discarded implausible accurate transcript %r; keeping %r", better[:80], heard)
                better = ""
            if better:
                log.get().info("refined %r -> %r (%d ms)", heard, better, round((self._clock() - t1) * 1000))
                heard, wake_command = better, strip_wake(better)
                if wake_command is None and not was_awake:     # the accurate model dropped the wake word the fast one heard
                    wake_command = better
        command = wake_command if wake_command is not None else heard
        addressed = wake_command is not None
        if (not addressed and not self._expecting() and not looks_like_request(command) and not is_dismissal(command)
                and not (self.recently_interrupted() and normalize(command) in STOP_WORDS)):   # follow-up window, no wake phrase, and not a request
            log.get().info("ignored side-talk during the follow-up window (%d words)", len(command.split()))
            self._emit("ignored", "")
            return
        if len(command.split()) > MAX_COMMAND_WORDS:       # nobody gives a 40-word order: this is noise, music or a runaway transcript
            log.get().warning("ignored an implausibly long %d-word 'command'", len(command.split()))
            self._emit("ignored", "")
            return
        while command and (again := strip_wake(command)) is not None:      # "Hey Nova, hey Nova, open firefox"
            command = again
        log.get().info("heard %r -> command %r (awake=%s, stt %d ms)", heard, command, was_awake, stt_ms)
        spoken = normalize(command).replace(".", " ").split() if command else []
        if command and not self._expecting() and (not spoken or all(w in FILLER_WORDS for w in spoken)):    # "uh", "can you…", "okay"
            command = ""
            if not addressed:                                # filler in the follow-up window is not a call: say nothing
                self._emit("ignored", "")
                return
        if command and self.recently_interrupted() and normalize(command) in STOP_WORDS:      # "stop" after cutting her off: she is already quiet
            with self._lock:
                self._open, self._awake_until, self._busy = True, self._clock() + FOLLOW_UP_S, False
            self._emit("listening", "")
            return
        if not command and (m := _FAREWELL.search(heard)):  # "Good night, Nova" is goodbye, not hello
            self._farewell("Good night!" if "night" in m.group(1).lower() else "Goodbye!")
            return
        if command and is_dismissal(command):
            self._end()
            return
        with self._lock:
            self._open, self._busy = True, True
        if not command or is_greeting(command):             # "Hey Nova" / "Hello Nova" / "Good morning Nova": greet, then listen
            self._greet(already_listening=was_awake)
            return
        self._answer(command)

    def _greet(self, already_listening: bool) -> None:
        if self.recently_interrupted() or self._clock() - self._last_greeting_at < GREETING_COOLDOWN_S:   # no greeting right after being cut off, or twice in a row
            with self._lock:
                self._awake_until = self._clock() + FOLLOW_UP_S
            self._emit("listening", "")
            return
        self._last_greeting_at = self._clock()
        text = self._greeter(already_listening)
        log.get().info("greeting %r", text)
        self._emit("greet", text)
        self._speak(text)
        with self._lock:
            self._awake_until = self._clock() + FOLLOW_UP_S   # the user's turn starts when Nova has finished talking
        self._emit("listening", "")

    def _farewell(self, text: str) -> None:
        self._emit("reply", text)
        self._speak(text)
        self._end()

    def _answer(self, command: str) -> None:
        self._emit("heard", command)
        t2 = self._clock()
        try:
            result = self._brain.handle(command)
        except Exception:                                  # noqa: BLE001 — one failed request must not end the conversation
            log.get().exception("handling %r failed", command)
            result = type("R", (), {"ok": False, "say": "Sorry, something went wrong on my side"})()
        log.get().info("%s %r (%d ms)", "reply" if result.ok else "FAILED", result.say, round((self._clock() - t2) * 1000))
        self._emit("reply" if result.ok else "error", result.say)
        self._speak(result.say)
        with self._lock:
            self._awake_until = self._clock() + FOLLOW_UP_S   # follow-up window starts when Nova has finished talking
        self._emit("listening", "")


def run_listener(brain) -> int:
    """Terminal mode (`python -m assistant --listen`): the same engine as the app, reporting to the terminal."""
    from assistant.app import VoiceThread
    log.setup_logging()
    print(f'Listening — say "Hey Nova, open Firefox". Log: {log.log_path()}. Ctrl+C to stop.', file=sys.stderr)
    voice = VoiceThread(brain, log_event)
    voice.start()
    try:
        while voice.is_alive():
            voice.join(0.5)
    except KeyboardInterrupt:
        pass
    voice.stop()
    return 0
