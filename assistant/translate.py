"""Offline translation between English and the languages Nova is spoken to in (Hindi first): NLLB-200 (distilled, 600M, int8) run through ctranslate2, which
faster-whisper already depends on, with the model's own tokenizer.json read by `tokenizers`. Nothing leaves the laptop.

  Hindi speech -> Whisper writes it in Devanagari -> `to_english` -> the same rules and AI that handle English
  English reply -> `from_english` -> Devanagari -> the Hindi voice (only after the user asked "speak in Hindi")

The model is ~600 MB, downloaded once by tools/fetch_translate_model.py. Without it `default()` is None and Nova simply stays English."""
import os
import re
import threading
from pathlib import Path

MODEL = "JustFrederik/nllb-200-distilled-600M-ct2-int8"      # NLLB-200: CC-BY-NC-4.0 (non-commercial use), see docs/THIRD_PARTY.md
FILES = ("model.bin", "config.json", "shared_vocabulary.txt", "tokenizer.json", "tokenizer_config.json", "special_tokens_map.json")
MAX_TOKENS = 120
# Whisper's language code -> NLLB's
CODES = {"en": "eng_Latn", "hi": "hin_Deva", "bn": "ben_Beng", "ta": "tam_Taml", "te": "tel_Telu", "mr": "mar_Deva", "gu": "guj_Gujr", "pa": "pan_Guru",
         "ur": "urd_Arab", "kn": "kan_Knda", "ml": "mal_Mlym", "ne": "npi_Deva", "es": "spa_Latn", "fr": "fra_Latn", "de": "deu_Latn"}
_SENTENCE = re.compile(r"(?<=[.!?।])\s+")


def model_dir() -> Path:
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share") / "nova" / "models" / "translate" / "nllb-200-distilled-600M-ct2-int8"


def installed(directory=None) -> bool:
    d = Path(directory) if directory else model_dir()
    return all((d / f).is_file() for f in FILES)


IDLE_UNLOAD_S = float(os.environ.get("NOVA_TRANSLATE_IDLE_S", "120"))      # ~600 MB come back after this long unused; 0 = stay loaded


class Translator:
    """Loads on first use (about a second), is released after IDLE_UNLOAD_S without use; one translation at a time."""

    def __init__(self, directory=None, engine=None, tokenizer=None):
        self._dir = Path(directory) if directory else model_dir()
        self._engine, self._tok, self._lock = engine, tokenizer, threading.Lock()
        self._owns_engine, self._timer = False, None             # only an engine loaded here is ever released (a test or caller may supply its own)

    def _release_later(self):
        if IDLE_UNLOAD_S <= 0 or not self._owns_engine:
            return
        if self._timer is not None:
            self._timer.cancel()
        self._timer = threading.Timer(IDLE_UNLOAD_S, self._release)
        self._timer.daemon = True
        self._timer.start()

    def _release(self):
        with self._lock:
            self._engine = self._tok = None
            self._owns_engine = False

    def _load(self):
        if self._engine is None:
            import ctranslate2
            from tokenizers import Tokenizer
            self._tok = Tokenizer.from_file(str(self._dir / "tokenizer.json"))
            self._engine = ctranslate2.Translator(str(self._dir), device="cpu", compute_type="int8", intra_threads=2)
            self._owns_engine = True

    def _translate(self, text: str, source: str, target: str) -> str:
        pieces = self._tok.encode(text, add_special_tokens=False).tokens
        result = self._engine.translate_batch([[source, *pieces, "</s>"]], target_prefix=[[target]], beam_size=2, max_decoding_length=MAX_TOKENS)
        ids = [self._tok.token_to_id(t) for t in result[0].hypotheses[0][1:]]
        return self._tok.decode([i for i in ids if i is not None]).strip()

    def convert(self, text: str, source_lang: str, target_lang: str) -> str:
        """`text` from one Whisper-style language code ("hi") to another ("en"), a sentence at a time. "" when the language is not supported."""
        source, target = CODES.get(source_lang), CODES.get(target_lang)
        text = " ".join(text.split())
        if not text or source is None or target is None or source == target:
            return text if source == target else ""
        with self._lock:
            self._load()
            result = " ".join(self._translate(s, source, target) for s in _SENTENCE.split(text) if s.strip())
            self._release_later()
            return result

    def to_english(self, text: str, language: str) -> str:
        return self.convert(text, language, "en")

    def from_english(self, text: str, language: str) -> str:
        return self.convert(text, "en", language)


_default = []


def default():
    """The shared translator, or None when the model is not installed."""
    if not _default:
        _default.append(Translator() if installed() else None)
    return _default[0]


def release() -> None:
    """Free the translation model now (the conversation is over)."""
    if _default and _default[0] is not None:
        _default[0]._release()
