"""Local speech-to-text (faster-whisper). Audio never leaves the laptop, and once a model has been downloaded it is loaded from disk
only: no network request at start-up.

Two models work together (see VoiceLoop): a small FAST one that listens to everything and only decides "was that for Nova?", and a bigger
ACCURATE one that transcribes what was addressed to Nova, so music and chatter stay cheap while commands are understood properly.
Both are nudged toward your own vocabulary (the apps installed on this laptop), which is what turns "Deans" back into "Teams"."""
import os
import threading

import numpy as np

from assistant import log

RATE = 16000
FAST_MODEL = os.environ.get("NOVA_STT_FAST_MODEL", "small.en")    # the always-on gate: measured to find "Hey Nova" in 24/24 clips (base.en: 22/24)
ACCURATE_MODEL = os.environ.get("NOVA_STT_MODEL", "large-v3-turbo")   # multilingual: copes with Indian-accented English far better than the English-only medium.en (set NOVA_STT_MODEL=medium.en to go back)
MAX_PROMPT_NAMES = 12
MAX_NAME_CHARS = 24
MAX_NEW_TOKENS = 80                 # a spoken request is never longer than this; a runaway decode is cut off
# A segment Whisper itself was unsure about, or that is a loop of repeated text, is dropped rather than acted on.
MAX_COMPRESSION_RATIO, MIN_AVG_LOGPROB, MAX_NO_SPEECH_PROB = 2.4, -1.0, 0.6
CONFIDENT_LOGPROB = -0.35            # at or above this the quick transcript is trusted (measured: the genuinely misheard ones all fall below it)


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


def _threads() -> int:
    return max(2, min(8, (os.cpu_count() or 4) - 2))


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
    def __init__(self, model: str = FAST_MODEL, factory=None, names=()):
        self.model_name = model
        self._model = (factory or load_model)(model)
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

    def _transcribe(self, pcm: bytes) -> str:
        audio = np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768.0
        segments, _ = self._model.transcribe(audio, language="en", beam_size=1, vad_filter=False, initial_prompt=self._prompt,
                                             hotwords=self._hotwords, condition_on_previous_text=False, no_speech_threshold=0.5,
                                             temperature=0.0, without_timestamps=True,   # one decode pass, no slow re-tries: measured faster and more accurate
                                             max_new_tokens=MAX_NEW_TOKENS)
        kept = [s for s in segments if self._trusted(s)]
        logprobs = [lp for lp in (getattr(s, "avg_logprob", None) for s in kept) if lp is not None]
        self.confidence = min(logprobs) if logprobs else None
        text = " ".join(s.text.strip() for s in kept).strip()
        return "" if looks_hallucinated(text) else text

    @staticmethod
    def _trusted(segment) -> bool:
        """Drop segments Whisper itself flags as junk (all three scores are optional: fakes and old models may not set them)."""
        ratio, logprob, silence = (getattr(segment, a, None) for a in ("compression_ratio", "avg_logprob", "no_speech_prob"))
        if ratio is not None and ratio > MAX_COMPRESSION_RATIO:
            return False
        return not (silence is not None and logprob is not None and silence > MAX_NO_SPEECH_PROB and logprob < MIN_AVG_LOGPROB)


class BackgroundStt:
    """The accurate model, loaded on a background thread so listening starts at once. Until it is ready `transcribe` returns "" and the
    caller uses the quick transcript; once ready it behaves like LocalStt. It is warmed up on load, so the first real request is not slow."""

    def __init__(self, model: str = ACCURATE_MODEL, names=(), loader=LocalStt):
        import threading
        self.model_name, self._stt, self.ready, self.error = model, None, threading.Event(), ""
        threading.Thread(target=self._load, args=(loader, model, names), daemon=True, name="nova-stt-load").start()

    def _load(self, loader, model, names) -> None:
        try:
            self._stt = loader(model, names=names)
            log.get().info("accurate speech model %s is loaded and warm", model)
        except Exception as e:                           # noqa: BLE001 — without it Nova simply keeps using the quick transcript
            self.error = str(e)
            log.get().exception("could not load accurate speech model %s", model)
        finally:
            self.ready.set()

    def transcribe(self, pcm: bytes) -> str:
        return self._stt.transcribe(pcm) if self._stt is not None else ""
