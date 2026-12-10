"""The conversation loop: microphone -> local VAD -> local speech-to-text -> wake phrase -> command -> spoken reply.

"Hey Nova" (or the keyboard shortcut) opens a conversation, and it stays open until the user closes it ("Nova close", "close yourself", goodbye, the mic
button, Esc). While it is open every sentence is a request: no wake phrase is needed, and "Nova, ..." works too. Everything is reported through `emit(kind, text)`:
  wake      Nova was called (no command yet)          heard     the user's request (text)
  reply     answer, text                              error     answer that failed, text
  listening finished answering, waiting for the next request           end    conversation over
  ignored   speech that was not for Nova (never shown)"""
import math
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

def _idle_close_s():
    """NOVA_IDLE_CLOSE_S=<seconds>: opt in to closing after that much silence. Unset (the default): Nova stays open until she is told to close."""
    raw = os.environ.get("NOVA_IDLE_CLOSE_S", "").strip()
    return float(raw) if raw.replace(".", "", 1).isdigit() and float(raw) > 0 else None


IDLE_CLOSE_S = _idle_close_s()
RECENT_EXCHANGE_S = 20             # "just now": a reply within this long of something she said belongs to that exchange (a half-heard one is asked again, a verb she asked about is completed)
# While the conversation is open EVERYTHING the user says is input. Nothing is filtered out as "room noise" or "side-talk": the user is usually among people, so
# there is always other speech about, and any such filter ends up discarding the user's own request. Only a lone filler sound ("uh", "okay") is not input.
# Nova never acts on, or throws away, a doubtful transcript without a second opinion from the accurate model. It is loaded as soon as she is called, a
# doubtful request waits (this long, at most) for it to finish loading, and a follow-up she cannot judge gets its second look. If even that leaves nothing
# intelligible she asks to hear it again rather than answer something she invented ("Is that a little branch?" for "what is the capital of France").
ACCURATE_WAIT_S = 12
UNINTELLIGIBLE_LOGPROB = -1.25
SORRY = "Sorry, I didn't catch that. Could you say it again?"
MAX_REPEATS = 2                    # she asks to hear it again at most this many times in a row; then she stays quiet instead of looping
# How long a pause ends a sentence. 0.6 s cut people off mid-thought ("Okay Nova, can you...", a lone "Open."): a command gets more patience than the
# short wake phrase does.
VAD_END_SILENCE_S, VAD_END_SILENCE_AWAKE_S = 0.8, 1.2
# A request cut off after its verb: Nova asks "Open what?" and the next words finish it, instead of guessing from the last app she opened.
BARE_VERBS = frozenset({"open", "launch", "search", "find", "type", "message", "call", "text", "switch", "show", "remind", "send", "read", "write", "run"})
# Replies to "Open what?" that are not an answer: they cancel the question instead of becoming "open no".
NOT_AN_ANSWER = frozenset({"no", "nope", "nah", "yes", "yeah", "yep", "yup", "nothing", "never", "mind", "nevermind", "cancel"})
ECHO_TAIL_S = 0.5                 # room reverb after the speaker stops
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


_HESITATION = re.compile(r"^(?:u+h+|u+m+|h+m+|e+r+m*|a+h+|o+h+|m+)$")           # "uh", "uhhh", "hmmm", "erm", "mmm": a sound, not words


def is_filler(word: str) -> bool:
    return word in FILLER_WORDS or bool(_HESITATION.match(word))


def looks_like_request(text: str) -> bool:
    return "?" in text or bool(_REQUEST_START.match(normalize(text)))


def end_silence_for(awake: bool) -> float:
    """Seconds of quiet that close the sentence being spoken: patient once Nova is listening for a command, quicker while waiting for her name."""
    return VAD_END_SILENCE_AWAKE_S if awake else VAD_END_SILENCE_S


def bare_verb(command: str):
    """"Open." -> "open" when the whole command is one verb that needs an object; otherwise None."""
    words = normalize(command).replace(".", " ").split()
    return words[0] if len(words) == 1 and words[0] in BARE_VERBS else None
ALWAYS_REFINE = os.environ.get("NOVA_STT_ALWAYS_REFINE") == "1"     # accuracy over speed: always let the big model hear the request
MAX_UNADDRESSED_S = 9              # speech this long is only peeked at (below) unless Nova is already listening
WAKE_PEEK_S = 4.0                  # "Hey Nova" opens an utterance: for long speech only its first seconds are read to look for it
# Siri's two thresholds: a clearly heard wake phrase opens the conversation at once; one the model was only half sure of does not, but opens a short
# "second chance" window so saying it again works; one it was unsure about never does. Whisper's average log-probability is the score
# (None = the model did not report one: trusted). Every candidate is logged with its score, so these can be tuned from assistant.log.
WAKE_CONFIDENT_LOGPROB = float(os.environ.get("NOVA_WAKE_CONFIDENT", "-0.55"))
WAKE_MIN_LOGPROB = float(os.environ.get("NOVA_WAKE_MIN", "-1.1"))
SECOND_CHANCE_S = 6
GATED_WAKE_MIN_LOGPROB = -1.6      # when the keyword spotter ALSO heard her name, only a transcript that is plain junk is refused (genuine calls scored -0.8…-1.1 and were being thrown away)
# Only an explicit request to close ends the conversation. "Thanks", "never mind", "nothing" and "cancel" do not: the user may well have another task.
DISMISS = frozenset({"bye", "goodbye", "bye nova", "that's all", "thats all", "that will be all", "dismiss", "go away", "stop listening",
                     "i'm done", "im done", "you can go", "you can go now",
                     "close", "close it", "close this", "close that", "close assistant", "close the assistant", "close the ai assistant", "close the ai",
                     "close yourself", "close nova", "close down"})


DISMISS_WORDS = frozenset({"bye", "goodbye", "nova", "ok", "okay", "that's", "thats", "that", "will", "be", "all", "dismiss", "go", "away", "stop",
                           "listening", "i'm", "im", "done", "hey", "close", "yourself", "now", "please"})
DISMISS_CORE = frozenset({"bye", "goodbye", "dismiss", "done", "all", "away", "close", "yourself"})


GREETING_WORDS = frozenset({"hello", "hi", "hey", "hiya", "heya", "hola", "howdy", "greetings", "namaste", "good", "morning", "afternoon", "evening", "there",
                            "nova", "okay", "ok", "yo", "sup", "wassup"})
_FAREWELL = re.compile(r"\b(good ?night|goodbye|bye)\b", re.I)


# "Speak in Hindi" / "switch back to English": Nova answers in English unless asked. Speech in Hindi is understood (translated) whatever she answers in.
_ASKS_HINDI = re.compile(r"\b(?:speak|talk|reply|respond|answer|switch|change|go)\b.*\bhindi\b|\bhindi\s+(?:mein|me|voice)\b", re.I)
_ASKS_ENGLISH = re.compile(r"\b(?:speak|talk|reply|respond|answer|switch|change|go)\b.*\benglish\b|\bback to english\b", re.I)
LANGUAGE_ACK = {"hi": "I only speak English, but I understand Hindi.", "en": "Okay, I'll speak English."}      # replies are always English; Hindi is understood, never spoken


_NEGATED = re.compile(r"\b(?:don'?t|do not|dont|never|not|no|stop)\b")


def requested_language(command: str):
    """"speak in Hindi" -> "hi", "switch back to English" -> "en", anything else ("don't talk in Hindi") -> None."""
    text = normalize(command)
    if _NEGATED.search(text):
        return None
    if _ASKS_ENGLISH.search(text):
        return "en"
    return "hi" if _ASKS_HINDI.search(text) else None


def is_greeting(command: str) -> bool:
    """"hello", "good morning", "hi there": nothing but greeting words (said after the wake phrase)."""
    words = normalize(command).replace(".", " ").split()
    return bool(words) and all(w in GREETING_WORDS for w in words)


def is_dismissal(command: str) -> bool:
    """An explicit request to close ("close", "close yourself", "that's all", "Hey Nova, goodbye, bye bye"): only closing-words, and at least one real one."""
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


MIN_VERIFY_S = 0.8


class VoiceLoop:
    """No audio device in here, so the whole conversation logic is testable. Safe to use from three threads: the one that reads the
    microphone (`tick`, `is_echo`), the one that transcribes (`on_segment`) and whoever inspects `awake`.

    `stt` hears everything and decides whether it was meant for Nova; `refine` (optional, a bigger model) re-transcribes only what was,
    unless `trust(command)` says the quick transcription is already good enough to act on."""

    def __init__(self, brain, stt, say=lambda text: None, clock=time.monotonic, emit=log_event, refine=None, trust=None, greeter=None, doubt=None, expecting=None, stop_speech=None, early=None, early_cancel=None, pause_speech=None, resume_speech=None, is_playing=None, kws=None, translator=None, idle_close=None, voice=None, reply_language="en"):
        self._brain, self._stt, self._refine, self._say, self._clock, self._emit = brain, stt, refine, say, clock, emit
        self._shown = None                                 # the quick transcript already shown on screen for the request in progress
        self._trust = trust
        self._idle_close = idle_close or (lambda: IDLE_CLOSE_S)     # seconds of silence before an open conversation closes by itself (None: never)
        self._kws = kws                            # pass 1 of the wake gate: kws.find(pcm) -> where "Hey Nova" starts, or None (see assistant/kws.py)
        self._early_cancel = early_cancel or (lambda: None)
        self._seq, self._answered = 0, False       # _seq moves on when a finished sentence starts: a guess made for an earlier one is stale
        self._early = early                        # early(command): a clause of a sentence still being spoken (brain.early)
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
        self._doubtful_at, self._working = None, False   # when a half-heard wake phrase was last seen; whether "working" is on screen
        self._spoke = deque(maxlen=6)             # recent (start, end) intervals in which Nova itself was talking
        self._exchange_at = -1e9                  # when Nova last finished speaking to the user (an answer, a greeting or a question)
        self._close_gen = 0                       # moves on every time the user closes the window: whatever she was in the middle of then is dropped, never spoken or shown
        self._repeats = 0                         # "say it again" requests in a row
        self._dangling = None                     # (verb, expires) after a request that was cut off after its verb: "Open." -> "Open what?"
        self._translator, self._reply_lang = translator, "en"            # replies are always English (Hindi is only ever understood)   # the saved voice language (Settings), else English until the user says "speak in Hindi"; then what she says is translated (assistant/translate.py)
        self._voice = voice                        # voice.is_owner(pcm): only the enrolled voice is obeyed (assistant/voiceprint.py); None = everyone
        self._lock = threading.Lock()

    def _is_owner(self, pcm: bytes, was_awake: bool) -> bool:
        if self._voice is None:
            return True
        if was_awake and len(pcm) / 2 / RATE < MIN_VERIFY_S:       # a one-word follow-up is too short to recognise: trusted inside the owner's open conversation
            return True
        return self._voice.is_owner(pcm)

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

    def takes_over(self, pcm: bytes) -> bool:
        """Speech that started over her (she is frozen, so `pcm` is clean): is it input for her? While she is open everything said to her is; otherwise it must use her name."""
        return self.awake or self.heard_her_name(pcm)

    def wake_now(self) -> None:
        """The keyboard shortcut: open a conversation exactly as if "Hey Nova" had been said, but without the words and without the spoken greeting,
        so the user can start talking at once. If she is talking, she is silenced first."""
        if self.speaking or self.paused:
            self.interrupt()
        self._warm_accurate()
        with self._lock:
            self._open, self._busy = True, False
            self._awake_until, self._exchange_at = self._window_end(), self._clock()      # she was just called on purpose: what comes next is for her
        self._emit("listening", "")

    def close_conversation(self) -> None:
        """The user closed the window (mic button, Esc): silence her, forget the open conversation, and drop an answer still being worked out."""
        self.interrupt()
        with self._lock:
            self._close_gen, self._interrupted_at = self._close_gen + 1, -1e9        # a close is not "being cut off": the next call greets as usual
            self._awake_until, self._open, self._busy, self._dangling, self._repeats = 0.0, False, False, None, 0
        self._emit("end", "explicit")                      # tell the service: it frees the models and, in on-demand mode, lets go of the microphone

    def _window_end(self) -> float:
        """When the open conversation ends by itself: never, unless NOVA_IDLE_CLOSE_S asked for it."""
        seconds = self._idle_close()
        return math.inf if seconds is None else self._clock() + seconds

    def _warm_accurate(self) -> None:
        warm = getattr(self._refine, "warm", None)
        if warm is not None:
            warm()

    def _accurate(self, pcm: bytes, heard: str) -> str:
        """What the accurate model makes of `pcm`, waiting (a bounded time) for it to finish loading. "" when it is unavailable or its text is implausible."""
        wait = getattr(self._refine, "wait_loaded", None)
        if wait is not None and not wait(ACCURATE_WAIT_S):
            return ""                                      # it could not be loaded (yet): do not ask an unloaded model
        better = self._refine.transcribe(boost(pcm)).strip()
        if better and not plausible_refinement(heard, better):
            log.get().warning("discarded implausible accurate transcript %r; keeping %r", better[:80], heard)
            return ""
        return better

    def interrupt(self) -> None:
        """The user said her name over her (or pressed stop): silence her for good. What the user says next is theirs, not her echo."""
        with self._lock:
            was_speaking = self._speaking_since is not None
            self._barged, self._interrupted_at, self._speaking_since, self._paused_at = True, self._clock(), None, None
        if was_speaking:
            log.get().info("interrupted: Nova stopped talking")
        self._stop_speech()

    @property
    def reply_language(self) -> str:
        return self._reply_lang

    def _localize(self, text: str) -> str:
        """`text` in the language the user asked her to speak (English unless Hindi was asked for). Whatever cannot be translated is said as it is."""
        if self._reply_lang == "en" or not text:
            return text
        from assistant.tts import is_hindi
        if is_hindi(text):
            return text
        translator = self._translator
        if translator is None:
            from assistant import translate
            translator = translate.default()
        try:
            return (translator.from_english(text, self._reply_lang) if translator else "") or text
        except Exception:                                  # noqa: BLE001 — a translation failure must never leave her silent
            log.get().exception("could not translate the reply into %s", self._reply_lang)
            return text

    def _speak(self, text: str) -> None:
        text = self._localize(text)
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

    def _end(self, explicit: bool = False) -> None:
        """Close the conversation. `explicit`: the user asked for it (thanks, goodbye, stop), so the window closes even with a page open on it."""
        with self._lock:
            self._awake_until, self._open, self._dangling, self._repeats = 0.0, False, None, 0
        self._emit("end", "explicit" if explicit else "")

    def _trusted(self, command: str) -> bool:
        """The rules already understand this command (and it will not fail): its transcription score does not matter."""
        return bool(self._trust and self._trust(command) and not (self._doubt and self._doubt(command)))

    def _ask_repeat(self) -> None:
        log.get().info("could not make out the request: asking to hear it again")
        gen = self._close_gen
        with self._lock:
            self._open, self._busy = True, True
            self._repeats += 1
        self._emit("reply", SORRY)
        self._speak(SORRY)
        if self._close_gen != gen:                         # the user closed the window while she was speaking: that is final
            return
        with self._lock:
            self._awake_until = self._window_end()
            self._exchange_at = self._clock()
        self._emit("listening", "")

    def _dangling_active(self) -> bool:
        with self._lock:                                   # one read: tick() clears it from the microphone thread
            pending = self._dangling
        return pending is not None and self._clock() < pending[1]

    def _finish_dangling(self, command: str) -> str:
        """The words that follow a cut-off verb complete it ("WhatsApp." -> "open WhatsApp."); a whole new request just replaces it."""
        with self._lock:
            pending, self._dangling = self._dangling, None
        if pending and command and self._clock() < pending[1] and not looks_like_request(command):
            return f"{pending[0]} {command}"
        return command

    def _cancel_dangling(self) -> None:
        """"No" / "hmm" after "Open what?": nothing to open. Keep listening; do not turn it into a command."""
        with self._lock:
            self._dangling, self._open, self._busy = None, True, False
            self._awake_until = self._window_end()
        self._emit("listening", "")

    def _ask_what(self, verb: str) -> None:
        text = f"{verb.capitalize()} what?"
        log.get().info("request cut off after %r: asking what", verb)
        gen = self._close_gen
        with self._lock:
            self._open, self._busy = True, True
        self._emit("reply", text)
        self._speak(text)
        if self._close_gen != gen:
            return
        with self._lock:                                   # the user's turn starts when she has finished asking, not before
            self._awake_until, self._exchange_at = self._window_end(), self._clock()
            self._dangling = (verb, self._clock() + RECENT_EXCHANGE_S)
        self._emit("listening", "")

    def tick(self) -> None:
        """Call regularly: closes the conversation after IDLE_CLOSE_S of silence, if that was asked for (by default it never closes by itself)."""
        with self._lock:
            expired = self._open and not self._busy and self._clock() >= self._awake_until
            overdue = self._paused_at is not None and self._clock() - self._paused_at > PAUSE_TIMEOUT_S
        if overdue:                                        # nothing intelligible came of it: do not leave her frozen
            self.resume()
        if expired:
            log.get().info("conversation closed (silence)")
            self._end()

    @property
    def busy(self) -> bool:
        with self._lock:
            return self._busy or self._speaking_since is not None

    @property
    def seq(self) -> int:
        return self._seq

    def on_partial(self, pcm: bytes, token=None) -> None:
        """The speech so far of a sentence still being spoken. If it is for Nova, hand its command to `early`, which acts only on what is certain.
        `token` is `seq` as it was when the speech was captured: a guess that outlived its sentence is dropped, and one never waits for the model."""
        if self._early is None or self.busy or self.paused or (token is not None and token != self._seq):
            return
        if not self._is_owner(pcm, self.awake):
            return
        if self._kws is not None and not self.awake:           # nobody has called Nova: the cheap detector decides whether Whisper is worth running at all
            start = self._kws.find(pcm)
            if start is None:
                return
            pcm = pcm[start * 2:]
            self._warm_accurate()
        decode = getattr(self._stt, "try_transcribe", None)
        heard = decode(boost(pcm)) if decode else self._stt.transcribe(boost(pcm))
        if heard is None or self.busy or self.paused or (token is not None and token != self._seq):      # model was busy, or the sentence ended meanwhile
            return
        heard = heard.strip()
        command = strip_wake(heard) if heard else None
        if command is None:
            command = heard if heard and self.awake and looks_like_request(heard) else None
        if command:
            self._early(command)

    def on_segment(self, pcm: bytes, started: float = None) -> None:
        """`started` = when the speech began (monotonic clock). Judging the follow-up window by that, not by when transcription got round
        to it, keeps a busy transcriber from making the window expire under a command that was spoken in time. While a request is being
        transcribed, answered and spoken the conversation cannot time out (`_busy`)."""
        self._seq += 1
        self._answered = False
        try:
            self._process(pcm, self._clock() if started is None else started)
        finally:
            with self._lock:
                self._busy = False
            if not self._answered:
                self._early_cancel()                       # ignored or not for Nova: whatever an early start did belongs to no sentence

    def _show_working(self, label: str) -> None:
        """Tell the screen Nova is busy (hearing / understanding), so the wait is never a blank bar."""
        self._working = True
        self._emit("working", label)

    def _drop(self, text: str, was_awake: bool) -> None:
        """Speech that came to nothing. If "working" was on screen it is taken down again: back to listening, or closed when nobody had called Nova."""
        self._emit("ignored", text)
        if self._working:
            self._working = False
            self._emit("listening" if was_awake else "end", "")

    def _wake_allowed(self, score, spotted: bool = False) -> bool:
        """The two-threshold gate for a wake phrase heard while Nova was not listening (see WAKE_CONFIDENT_LOGPROB). `score` is the confidence of the model that heard it.
        `spotted`: the keyword spotter heard it too, which is a second opinion: then the gate only refuses junk."""
        if spotted:
            return score is None or score >= GATED_WAKE_MIN_LOGPROB
        if score is None or score >= WAKE_CONFIDENT_LOGPROB:
            self._doubtful_at = None
            return True
        now = self._clock()
        if score < WAKE_MIN_LOGPROB:
            return False
        if self._doubtful_at is not None and now - self._doubtful_at <= SECOND_CHANCE_S:
            self._doubtful_at = None
            return True
        self._doubtful_at = now
        return False

    def _process(self, pcm: bytes, started: float) -> None:
        with self._lock:
            was_awake = started < self._awake_until
            self._busy = was_awake                         # speech inside an open conversation is a request until proven otherwise
            gen = self._close_gen
        self._working = False
        seconds = len(pcm) / 2 / RATE
        if not self._is_owner(pcm, was_awake):
            log.get().info("not the owner's voice (%.2f): ignored", getattr(self._voice, "last_score", 0.0))
            self._emit("ignored", "")
            self._busy = False
            return
        gated = False                                          # the keyword spotter already confirmed "Hey Nova" in this audio
        if not was_awake and self._kws is not None:           # pass 1: a small detector, not Whisper, decides whether this might be "Hey Nova"
            start = self._kws.find(pcm)
            if start is None:
                log.get().info("not a call to Nova (%.0f s of speech, wake score %.2f)", seconds, getattr(self._kws, "last_score", 0.0))
                self._emit("ignored", "")
                return
            pcm, gated = pcm[start * 2:], True                 # from just before the phrase on: bounds the work however long the speech was
            log.get().info("wake phrase spotted (score %.2f): confirming", getattr(self._kws, "last_score", 0.0))
            self._warm_accurate()                              # the request is coming: have the accurate model ready for it
        elif not was_awake and seconds > MAX_UNADDRESSED_S:    # music, a video, a long conversation: nobody says "Hey Nova …" for 10 s
            opening = pcm[:int(WAKE_PEEK_S * RATE) * 2]        # …but "Hey Nova" opens what is said, so it is looked for there instead of dropping everything
            if strip_wake(self._stt.transcribe(boost(opening)).strip()) is None:
                log.get().info("skipped %.0f s of speech: its opening was not a call to Nova", seconds)
                self._emit("ignored", "")
                return
        if was_awake:
            self._show_working("One moment")
        t0 = self._clock()
        heard = self._stt.transcribe(boost(pcm)).strip()
        stt_ms = round((self._clock() - t0) * 1000)
        if not heard:                                      # (Whisper talking to itself, "this way, this way, this way", is already blanked by LocalStt)
            self._drop("", was_awake)
            return
        wake_command = strip_wake(heard, anywhere=gated)
        wake_score = getattr(self._stt, "confidence", None)       # how sure the model that found the wake phrase was
        if wake_command is None and not was_awake and gated and self._refine is not None:       # the spotter heard "Hey Nova" but the quick model lost it: ask the accurate one
            better = self._accurate(pcm, heard)
            if better and (again := strip_wake(better, anywhere=True)) is not None:
                log.get().info("the accurate model found the wake phrase the quick one missed: %r -> %r", heard, better)
                heard, wake_command = better, again
                wake_score = getattr(self._refine, "confidence", None)      # judged by the accurate model's score: the quick one's was for words it got wrong
            elif better and getattr(self._refine, "language", "en") != "en":
                log.get().info("called in %s: the spotter heard her name, so the translation is the request: %r", self._refine.language, better)
                heard, wake_command = better, better            # translated speech rarely keeps the name (Nova is not a Hindi word): the spotter vouched for it
        if wake_command is None and not was_awake:
            # When the spotter was sure of the phrase, what Whisper made of it is the only clue to why it was lost; only its first words are kept (the full
            # text needs NOVA_ASSISTANT_DEBUG=1), so a stretch of private conversation is never written to the log.
            detail = f": {heard!r}" if log.debug_enabled() else (f" (starts: {heard[:40]!r})" if gated else "")
            log.get().info("ignored speech (%d chars, stt %d ms)%s", len(heard), stt_ms, detail)
            self._drop(heard, was_awake)
            return
        if wake_command == "" and not was_awake:      # a bare call: the score is about the wake phrase itself. With a command after it the score is mostly about the command's words
            score = wake_score
            if not self._wake_allowed(wake_score, spotted=gated):
                log.get().info("wake phrase not acted on: model score %s (confident from %.2f, never below %.2f)%s", None if score is None else round(score, 2),
                               WAKE_CONFIDENT_LOGPROB, WAKE_MIN_LOGPROB, f": {heard!r}" if log.debug_enabled() else "")
                self._drop(heard, was_awake)
                return
        if not was_awake:
            self._show_working("Understanding")                # called by name: show that Nova is on it while the request is understood
        quick = wake_command if wake_command is not None else heard
        with self._lock:
            self._busy = True                              # it is for Nova: hold the conversation open while it is understood
        confidence = getattr(self._stt, "confidence", None)
        sure = not ALWAYS_REFINE and confidence is not None and confidence >= CONFIDENT_LOGPROB   # the quick model was sure of every word
        if sure and self._doubt and quick and self._doubt(quick):          # …but acting on it would fail (no such app, no such person)
            log.get().info("quick transcript %r would fail (%s): asking the accurate model", quick, "unknown app or contact")
            sure = False
        score = confidence                                     # how sure the model was of what is finally acted on
        if quick and (confidence is None or confidence >= CONFIDENT_LOGPROB) and is_dismissal(quick):
            log.get().info("close requested (%r): ending the conversation without the big model", quick)       # "Nova close" needs no big model, no AI, no second opinion
            self._end(explicit=True)
            return
        self._shown = None
        if self._refine is not None and quick and not sure and not self._trusted(quick):   # it WAS for Nova: transcribe it properly
            words = normalize(quick).replace(".", " ").split()
            if any(not is_filler(w) and w not in NOT_AN_ANSWER for w in words):
                self._shown = quick
                self._emit("heard", quick)                     # the wait for the accurate model starts here: what was heard is on screen already, a better reading replaces it
            t1 = self._clock()
            better = self._accurate(pcm, heard)
            if better:
                log.get().info("refined %r -> %r (%d ms)", heard, better, round((self._clock() - t1) * 1000))
                score = getattr(self._refine, "confidence", None)
                heard, wake_command = better, strip_wake(better, anywhere=gated)
                if wake_command is None and not was_awake:     # the accurate model dropped the wake word the fast one heard
                    wake_command = better
        if self._close_gen != gen:                         # the user closed the window while this was being transcribed (it can take seconds): drop it silently
            log.get().info("request dropped: the window was closed while it was being heard")
            self._working = False
            return
        command = wake_command if wake_command is not None else heard
        addressed = wake_command is not None
        if len(command.split()) > MAX_COMMAND_WORDS:       # nobody gives a 40-word order: this is noise, music or a runaway transcript
            log.get().warning("ignored an implausibly long %d-word 'command'", len(command.split()))
            self._drop("", was_awake)
            return
        while command and (again := strip_wake(command)) is not None:      # "Hey Nova, hey Nova, open firefox"
            command = again
        log.get().info("heard %r -> command %r (awake=%s, stt %d ms, score %s)", heard, command, was_awake, stt_ms,
                       None if getattr(self._stt, "confidence", None) is None else round(self._stt.confidence, 2))
        spoken = normalize(command).replace(".", " ").split() if command else []
        if spoken and not self._expecting() and self._dangling_active() and all(w in NOT_AN_ANSWER or is_filler(w) for w in spoken):
            log.get().info("reply %r cancels the cut-off request", command)
            self._cancel_dangling()
            return
        if command and not self._expecting() and (not spoken or all(is_filler(w) for w in spoken)):    # "uh", "can you…", "okay"
            command = ""
            if not addressed:                                # filler in the follow-up window is not a call: say nothing
                self._drop("", was_awake)
                return
        if command and self.recently_interrupted() and normalize(command) in STOP_WORDS:      # "stop" after cutting her off: she is already quiet, and the chat is over
            log.get().info("stopped by the user: closing the conversation")
            self._end(explicit=True)
            return
        if not command and (m := _FAREWELL.search(heard)):  # "Good night, Nova" is goodbye, not hello
            self._farewell("Good night!" if "night" in m.group(1).lower() else "Goodbye!")
            return
        if command and is_dismissal(command):
            self._end(explicit=True)
            return
        if (command and not is_greeting(command) and score is not None and score < UNINTELLIGIBLE_LOGPROB
                and not self._expecting() and not self._trusted(command)):        # (an answer to HER question — a name, a yes — often scores low and is exactly right)
            if self._repeats >= MAX_REPEATS:
                log.get().info("transcript %r scored %.2f: not asking a third time", command[:60], score)
                self._drop("", was_awake)
                return
            log.get().info("transcript %r scored %.2f with no better reading: asking to repeat", command[:60], score)
            self._ask_repeat()
            return
        command = self._finish_dangling(command)
        with self._lock:
            self._open, self._busy = True, True
        if command and (language := requested_language(command)) is not None:
            self._switch_language(language)
            return
        if not command or is_greeting(command):             # "Hey Nova" / "Hello Nova" / "Good morning Nova": greet, then listen
            self._greet(already_listening=was_awake)
            return
        if not self._expecting() and (verb := bare_verb(command)) is not None:      # "Open." and nothing after it: ask, do not guess (but "Read" can answer HER question)
            self._ask_what(verb)
            return
        self._answer(command)

    def _greet(self, already_listening: bool) -> None:
        if self.recently_interrupted() or self._clock() - self._last_greeting_at < GREETING_COOLDOWN_S:   # no greeting right after being cut off, or twice in a row
            with self._lock:
                self._awake_until = self._window_end()
            self._emit("listening", "")
            return
        self._last_greeting_at = self._clock()
        gen = self._close_gen
        text = self._localize(self._greeter(already_listening))
        log.get().info("greeting %r", text)
        self._emit("greet", text)
        self._speak(text)
        if self._close_gen != gen:                         # closed while she was greeting
            return
        with self._lock:
            self._repeats = 0
            self._awake_until = self._window_end()   # the user's turn starts when Nova has finished talking
            self._exchange_at = self._clock()
        self._emit("listening", "")

    def _switch_language(self, language: str) -> None:
        """"Speak in Hindi": from now on the AI answers in Hindi and the Hindi voice reads it (until "speak English"). Her own words stay as they are."""
        gen = self._close_gen
        text = LANGUAGE_ACK[language]
        log.get().info("asked to speak %s: replies stay English", language)
        self._answered = True
        self._emit("reply", text)
        self._speak(text)
        if self._close_gen != gen:
            return
        with self._lock:
            self._awake_until, self._exchange_at = self._window_end(), self._clock()
        self._emit("listening", "")

    def _farewell(self, text: str) -> None:
        self._emit("reply", text)
        self._speak(text)
        self._end(explicit=True)

    def _answer(self, command: str) -> None:
        self._answered = True
        self._repeats = 0
        gen = self._close_gen
        if command != self._shown:                         # (already on screen from the quick transcript: not shown twice)
            self._emit("heard", command)
        self._shown = None
        t2 = self._clock()
        try:
            result = self._brain.handle(command)
        except Exception:                                  # noqa: BLE001 — one failed request must not end the conversation
            log.get().exception("handling %r failed", command)
            result = type("R", (), {"ok": False, "say": "Sorry, something went wrong on my side"})()
        if self._close_gen != gen:                         # the user closed the window while it was being worked out: no late answer pops it open again
            log.get().info("answer to %r dropped: the window was closed meanwhile", command)
            return
        say = self._localize(result.say)
        log.get().info("%s %r (%d ms)", "reply" if result.ok else "FAILED", say, round((self._clock() - t2) * 1000))
        self._emit("reply" if result.ok else "error", say)
        self._speak(say)
        if self._close_gen != gen:                         # closed while she was speaking: the window stays closed and nothing listens on
            return
        with self._lock:
            self._awake_until = self._window_end()   # follow-up window starts when Nova has finished talking
            self._exchange_at = self._clock()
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
