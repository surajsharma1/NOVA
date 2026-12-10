"""Local speech-to-text (faster-whisper). Audio never leaves the laptop, and once a model has been downloaded it is loaded from disk
only: no network request at start-up.

Two models work together (see VoiceLoop): a small FAST one that listens to everything and only decides "was that for Nova?", and a bigger
ACCURATE one that transcribes what was addressed to Nova, so music and chatter stay cheap while commands are understood properly.
Both are nudged toward your own vocabulary (the apps installed on this laptop), which is what turns "Deans" back into "Teams"."""
import gc
import os
import threading
import time

import numpy as np

from assistant import log

RATE = 16000
# Defaults chosen from tools/speech_bench.py on this laptop (2 threads, same 84 clips; CPU seconds per second of speech / RAM / words wrong):
#   base.en 0.53 / 312 MB / 11.8%    small.en 1.43 / 682 MB / 12.7%    small 1.42 / 893 MB / 11.2%    large-v3-turbo 6.58 / 1836 MB / 12.1%
# large-v3-turbo costs 12x the CPU (fan noise) for no measured gain: NOVA_STT_MODEL=small and NOVA_STT_FAST_MODEL=base.en are the light alternatives.
FAST_MODEL = os.environ.get("NOVA_STT_FAST_MODEL", "small.en")      # the always-on gate (the cheap wake detector in kws.py decides when it runs at all)
ACCURATE_MODEL = os.environ.get("NOVA_STT_MODEL", "large-v3-turbo")         # multilingual, so Hindi is still heard and translated
MAX_PROMPT_NAMES = 12
MAX_NAME_CHARS = 24
MAX_NEW_TOKENS = 80                 # a spoken request is never longer than this; a runaway decode is cut off
# A segment Whisper itself was unsure about, or that is a loop of repeated text, is dropped rather than acted on.
MAX_COMPRESSION_RATIO, MIN_AVG_LOGPROB, MAX_NO_SPEECH_PROB = 2.4, -1.0, 0.6
CONFIDENT_LOGPROB = -0.35            # at or above this the quick transcript is trusted (measured: the genuinely misheard ones all fall below it)
# Hindi (or any other language) in, English out. The accurate model is multilingual: it writes what was said in its own language and assistant.translate
# turns that into English (large-v3-turbo's built-in "translate" hands the Hindi back unchanged, and medium's is poor).
# Nova speaks English and Hindi. The detector often files Hindi speech under a neighbouring language (a synthetic Hindi "गाना बंद करो" came out as Tamil), so
# any of these is taken to be Hindi and decoded as such.
HINDI_LOOKALIKES = frozenset({"ur", "mr", "ne", "sa", "ta", "te", "bn", "pa", "gu", "kn", "ml", "as", "sd"})
MIN_LANGUAGE_PROB = 0.85             # (was 0.6: on noisy audio the small model 'detected' Hindi, Malayalam, Korean, Urdu and Javanese at 0.4-0.8 and Nova answered nonsense) how sure the language detector must be before the audio is treated as not English


def _foreign_script(text: str) -> bool:
    """Is most of `text` written in a non-Latin alphabet (Devanagari, Arabic, ...)?"""
    letters = [c for c in text if c.isalpha()]
    return bool(letters) and sum(1 for c in letters if ord(c) > 0x024F) / len(letters) > 0.5


def looks_hallucinated(text: str) -> bool:
    """A repeating loop ("Kravik Kravik Kravik …"), a very long ramble, or one word dominating: Whisper talking to itself, not the user."""
    words = text.lower().split()
    if len(words) > 60:
        return True
    words = [w.strip(",.!?") for w in words]
    run = best = 1
    for a, b in zip(words, words[1:]):
        run = run + 1 if a == b else 1
        best = max(best, run)
    if best >= 4 or (len(words) >= 8 and len(set(words)) / len(words) < 0.4):
        return True
    for n in (2, 3, 4):                          # "this way, this way, this way": a phrase said over and over
        for i in range(len(words) - 3 * n + 1):
            if words[i:i + n] == words[i + n:i + 2 * n] == words[i + 2 * n:i + 3 * n]:
                return True
    return False


def plausible_refinement(fast: str, better: str) -> bool:
    """Is the accurate transcript a sane improvement on the quick one? A hallucination is usually far longer than what was really said."""
    return bool(better) and not looks_hallucinated(better) and len(better) <= max(80, 2.5 * len(fast) + 20)


def vocabulary_file():
    from pathlib import Path
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share") / "nova" / "vocabulary.txt"


def personal_names(path=None) -> list:
    """Names you want Nova to recognise (people, projects, products): one per line in ~/.local/share/nova/vocabulary.txt; # starts a comment.
    Whisper has never heard "Tarun" or your project names, so without this it writes the nearest common word instead."""
    try:
        lines = (path or vocabulary_file()).read_text(encoding="utf-8").splitlines()
    except OSError:
        lines = []
    words = [l.split("#")[0].strip() for l in lines if l.split("#")[0].strip()]
    if path is None:                                    # the people Nova can message are exactly the names it must hear correctly
        try:
            from assistant.contacts import Contacts
            words += Contacts().names()
        except Exception:                               # noqa: BLE001 — vocabulary is an optimisation, never a failure
            pass
    return list(dict.fromkeys(words))[:MAX_PROMPT_NAMES]


def vocabulary(names=()) -> list:
    """A SHORT list of names to bias recognition toward: the people in your contacts and the words in your vocabulary file, which Whisper has
    never heard. Installed app names are deliberately NOT included: a long list in the prompt gets recited back on quiet audio (it once turned
    "open Chrome" into "open Chrome Remote Desktop, Gwenview, …"); app names are fixed afterwards by matching against what is installed."""
    seen, out = set(), []
    for name in [*personal_names(), *names]:
        name = " ".join(str(name).split())
        key = name.lower()
        if 2 <= len(name) <= MAX_NAME_CHARS and key not in seen and name.isprintable():
            seen.add(key)
            out.append(name)
    return out[:MAX_PROMPT_NAMES]


MAX_THREADS = 8                     # more threads finish a decode sooner but burn more total CPU, heat and battery: speech is short, two is plenty (NOVA_STT_THREADS to change)


def _threads() -> int:
    override = os.environ.get("NOVA_STT_THREADS", "")
    if override.isdigit() and int(override) > 0:
        return int(override)
    return max(2, min(MAX_THREADS, (os.cpu_count() or 4) - 2))


def load_model(name: str):
    """Load from the local cache only; download exactly once if the model has never been fetched."""
    from faster_whisper import WhisperModel
    kwargs = {"device": "cpu", "compute_type": "int8", "cpu_threads": _threads()}
    try:
        return WhisperModel(name, local_files_only=True, **kwargs)
    except Exception:                                    # noqa: BLE001 — not cached yet: the one-time download
        log.get().info("speech model %s is not on disk yet: downloading once", name)
        return WhisperModel(name, **kwargs)


class LocalStt:
    def __init__(self, model: str = FAST_MODEL, factory=None, names=(), multilingual: bool = False, translator=None, languages: str = "en,hi"):
        """`multilingual`: speech in Hindi is translated to English (with `translator`, default assistant.translate.default()).
        `languages` ("en,hi", "en" or "hi", Settings → Speech language) is every language that is ever considered: no other is detected, so noise is never read as Korean."""
        self._languages = frozenset(p for p in str(languages).split(",") if p in ("en", "hi")) or frozenset({"en", "hi"})
        self.model_name = model
        self._model = (factory or load_model)(model)
        self._multilingual, self._translator = multilingual, translator
        self.language = "en"            # language of the last transcription ("hi": it was Hindi and `transcribe` returned its English translation)
        self._lock = threading.Lock()   # the listener and the transcriber may both ask: one decode at a time
        self.confidence = None          # worst average log-probability among the segments of the last transcription (None: unknown / nothing heard)
        words = vocabulary(names)
        self._prompt = "Hey Nova."                       # nothing else: see vocabulary()
        self._hotwords = ", ".join(words) or None
        try:                                   # the first real transcription is several times slower: pay that now, not on "Hey Nova"
            self.transcribe(b"\x00\x00" * RATE)
        except Exception:                      # noqa: BLE001 — warm-up is only an optimisation
            pass

    def transcribe(self, pcm: bytes) -> str:
        """16 kHz mono 16-bit little-endian PCM in, text out."""
        with self._lock:
            return self._transcribe(pcm)

    def try_transcribe(self, pcm: bytes):
        """Like transcribe, but gives up at once (None) when the model is busy: for guesses made while someone is still talking, which must never make the
        finished sentence wait."""
        if not self._lock.acquire(blocking=False):
            return None
        try:
            return self._transcribe(pcm)
        finally:
            self._lock.release()

    def _transcribe(self, pcm: bytes) -> str:
        audio = np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768.0
        self.language = "en"
        if not self._multilingual or "hi" not in self._languages:
            return self._decode(audio, language="en")[0]
        if "en" not in self._languages:                           # Hindi only: no detection at all
            lang, prob, text = "hi", 1.0, self._decode(audio, language="hi")[0]
        else:
            text, info = self._decode(audio, language=None)       # detected on the way, from the same pass over the audio: English costs nothing extra
            lang, prob = self._english_or_hindi(info)
            if lang == "en":
                return text
            if getattr(info, "language", "hi") != "hi":
                text = self._decode(audio, language="hi")[0]      # said in Hindi but written down in a neighbour's alphabet: read it again as Hindi
        if (english := self._translate(text, lang, prob)) is not None:
            return english
        return self._decode(audio, language="en")[0]                # cannot be translated: read it as English

    @staticmethod
    def _english_or_hindi(info):
        """("en"|"hi", how sure): the detector's scores for every language are folded into these two, Hindi's neighbours (it often files Hindi under them) counting as Hindi."""
        probs = dict(getattr(info, "all_language_probs", None) or ())
        if not probs:
            lang, prob = getattr(info, "language", "en") or "en", getattr(info, "language_probability", 0.0)
            return ("hi", prob) if lang == "hi" or lang in HINDI_LOOKALIKES else ("en", prob)
        english = probs.get("en", 0.0)
        hindi = sum(p for lang, p in probs.items() if lang == "hi" or lang in HINDI_LOOKALIKES)
        total = english + hindi
        if total <= 0 or hindi / total < MIN_LANGUAGE_PROB:       # English unless Hindi is clearly the better reading
            return "en", 1.0
        return "hi", hindi / total

    def _decode(self, audio, language):
        """(text, info): `language` None = detect it."""
        segments, info = self._model.transcribe(audio, language=language, beam_size=1, vad_filter=False, initial_prompt=self._prompt,
                                                hotwords=self._hotwords, condition_on_previous_text=False, no_speech_threshold=0.5,
                                                temperature=0.0, without_timestamps=True,   # one decode pass, no slow re-tries: measured faster and more accurate
                                                max_new_tokens=MAX_NEW_TOKENS)
        kept = [s for s in segments if self._trusted(s)]
        logprobs = [lp for lp in (getattr(s, "avg_logprob", None) for s in kept) if lp is not None]
        self.confidence = min(logprobs) if logprobs else None
        text = " ".join(s.text.strip() for s in kept).strip()
        return ("" if looks_hallucinated(text) else text), info

    def _translate(self, native: str, lang: str, prob: float):
        """English for `native` (what was said, written in `lang`), or None when it should not be believed to be another language: the detector was
        unsure, the text is not in a non-Latin script (a short English phrase is often mistaken for Hindi but then still comes out in Latin letters), or no
        translation model is installed."""
        if prob < MIN_LANGUAGE_PROB or not _foreign_script(native):
            return None
        if self._translator is None:
            from assistant import translate
            self._translator = translate.default()
        if self._translator is None:
            return None
        try:
            english = self._translator.to_english(native, lang)
        except Exception:                                        # noqa: BLE001 — the translator could not load (out of memory): read it as English instead
            log.get().exception("could not translate %s speech", lang)
            return None
        if not english:
            return None
        self.language, self.confidence = lang, None              # (Whisper's score is for the foreign words; none of the English thresholds apply to a translation)
        log.get().info("heard %s (%.0f%% sure): %r -> %r", lang, prob * 100, native[:60], english[:80])
        return english

    @staticmethod
    def _trusted(segment) -> bool:
        """Drop segments Whisper itself flags as junk (all three scores are optional: fakes and old models may not set them)."""
        ratio, logprob, silence = (getattr(segment, a, None) for a in ("compression_ratio", "avg_logprob", "no_speech_prob"))
        if ratio is not None and ratio > MAX_COMPRESSION_RATIO:
            return False
        return not (silence is not None and logprob is not None and silence > MAX_NO_SPEECH_PROB and logprob < MIN_AVG_LOGPROB)


IDLE_UNLOAD_S = float(os.environ.get("NOVA_STT_IDLE_UNLOAD_S", "300"))   # the accurate model (~1.8 GB) is released after this long unused (a conversation keeps it loaded); 0 = keep it loaded always
WATCH_EVERY_S = 30
LOAD_RETRY_S = 60                   # after a failed load (offline, out of memory) wait this long before trying again


class BackgroundStt:
    """The accurate model, loaded on a background thread so listening is never held up. While it is not loaded `transcribe` returns "" and the
    caller uses the quick transcript. With `lazy` it is not loaded at start-up at all but on first use, and it is released again after `idle_s`
    without use (about 1.5 GB of memory back); the next request loads it again, so only the first request after a long idle uses the quick transcript."""

    def __init__(self, model: str = ACCURATE_MODEL, names=(), loader=LocalStt, lazy: bool = False, idle_s: float = IDLE_UNLOAD_S, clock=time.monotonic):
        self.model_name, self._stt, self.ready, self.error = model, None, threading.Event(), ""
        self.confidence = None                          # of the last transcription it made (as LocalStt.confidence)
        self.language = "en"                            # …and the language that was spoken in it (as LocalStt.language)
        self._loader, self._names, self._idle_s, self._clock = loader, names, idle_s, clock
        self._guard, self._loading, self._last_used, self._busy, self._retry_at = threading.Lock(), False, clock(), 0, 0.0
        self._generation = 0                           # bumped by close(): a load that started before it is dropped when it lands
        if idle_s > 0:
            threading.Thread(target=self._watch, daemon=True, name="nova-stt-idle").start()
        if not lazy:
            self._begin_load()

    @property
    def loaded(self) -> bool:
        return self._stt is not None

    def _begin_load(self) -> None:
        with self._guard:
            if self._loading or self._stt is not None or self._clock() < self._retry_at:
                return
            self._loading = True
            self.ready.clear()
        threading.Thread(target=self._load, args=(self._generation,), daemon=True, name="nova-stt-load").start()

    def _load(self, generation: int) -> None:
        try:
            loaded = self._loader(self.model_name, names=self._names)
            if generation != self._generation:
                return                                   # released while loading: nobody wants it any more
            self._stt = loaded
            self.error = ""
            self._retry_at = 0.0
            self._last_used = self._clock()
            log.get().info("accurate speech model %s is loaded and warm", self.model_name)
        except Exception as e:                           # noqa: BLE001 — without it Nova simply keeps using the quick transcript
            self.error = str(e)
            self._retry_at = self._clock() + LOAD_RETRY_S
            log.get().exception("could not load accurate speech model %s", self.model_name)
        finally:
            with self._guard:
                self._loading = False
            self.ready.set()

    def warm(self) -> None:
        """Start loading now (no-op when loaded or loading): called the moment Nova is called, so the model is ready by the time the request is."""
        self._begin_load()

    def wait_loaded(self, timeout: float) -> bool:
        """Wait up to `timeout` seconds for the model to be usable (starting the load if needed). False if it could not be loaded in time."""
        if self._stt is not None:
            return True
        self._begin_load()
        with self._guard:
            loading = self._loading
        if loading:
            self.ready.wait(timeout)
        return self._stt is not None

    def transcribe(self, pcm: bytes) -> str:
        self.confidence, self.language = None, "en"      # never leave the score of an earlier utterance for the caller to mistake for this one
        with self._guard:
            model = self._stt
            if model is not None:
                self._busy += 1
        if model is None:
            self._begin_load()                           # (re)load for the next request; this one uses the quick transcript
            return ""
        try:
            text = model.transcribe(pcm)
            self.confidence = getattr(model, "confidence", None)
            self.language = getattr(model, "language", "en")
            return text
        finally:
            with self._guard:
                self._busy -= 1
                self._last_used = self._clock()          # idle time counts from the END of the decode

    def unload_if_idle(self) -> bool:
        with self._guard:
            if self._stt is None or self._loading or self._busy or self._clock() - self._last_used < self._idle_s:
                return False
            self._stt = None
            self.ready.clear()
        gc.collect()
        log.get().info("accurate speech model %s released after %.0f s idle", self.model_name, self._idle_s)
        return True

    def _watch(self) -> None:
        while True:
            time.sleep(WATCH_EVERY_S)
            self.unload_if_idle()

    def close(self) -> None:
        """Release the model now (the conversation is over). A load still under way is dropped when it lands; the next `warm()` loads it again."""
        with self._guard:
            released, self._stt = self._stt is not None, None
            self._generation += 1
            self._loading = False
            self.ready.clear()
        if released:
            log.get().info("accurate speech model %s released", self.model_name)


class LazyStt:
    """The quick model, loaded the first time it is needed (the wake-word spotter decides when that is) and dropped by `close()` when the conversation is over, so
    an idle Nova holds none of it. Used like a LocalStt: `transcribe`, `try_transcribe`, `confidence`, `language`, `model_name`."""

    def __init__(self, model: str = FAST_MODEL, loader=LocalStt, **loader_args):
        self.model_name, self._loader, self._args = model, loader, loader_args
        self._stt, self._guard = None, threading.Lock()
        self.confidence, self.language = None, "en"

    @property
    def loaded(self) -> bool:
        return self._stt is not None

    def _model(self):
        with self._guard:
            if self._stt is None:
                self._stt = self._loader(self.model_name, **self._args)
                log.get().info("quick speech model %s loaded", self.model_name)
            return self._stt

    def _report(self, model) -> None:
        self.confidence, self.language = getattr(model, "confidence", None), getattr(model, "language", "en")

    def transcribe(self, pcm: bytes) -> str:
        model = self._model()
        text = model.transcribe(pcm)
        self._report(model)
        return text

    def try_transcribe(self, pcm: bytes):
        """A guess made while someone is still talking: never loads the model, and never waits for one that is busy (None)."""
        model = self._stt
        if model is None:
            return None
        text = model.try_transcribe(pcm)
        if text is not None:
            self._report(model)
        return text

    def close(self) -> None:
        with self._guard:
            released, self._stt = self._stt is not None, None
        if released:
            log.get().info("quick speech model %s released", self.model_name)
