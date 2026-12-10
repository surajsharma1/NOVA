"""Nova's voice. Piper (neural, offline) when its voice file is installed; otherwise speech-dispatcher if it has a real engine;
otherwise Nova stays silent and only shows the answer. Playback goes through PipeWire/PulseAudio with a fixed argv."""
import hashlib
import os
import re
import signal
import subprocess
import tempfile
import threading
import urllib.request
import wave
from pathlib import Path

VOICE = "en_US-lessac-high"                        # the high-quality voice (what tools/fetch_voice_model.py downloads)
MEDIUM_VOICE = "en_US-lessac-medium"
# Measured (tools/speech_bench.py tts; CPU seconds per second of speech / RAM): Kokoro 1.24 / 645 MB, Piper high 0.79 / 175 MB, Piper medium 0.15 / 130 MB.
# Kokoro is the default again, then Piper high; NOVA_VOICE=light picks the cheap Piper medium voice instead.
FALLBACK_VOICES = (MEDIUM_VOICE,)
BASE = "https://huggingface.co/rhasspy/piper-voices/resolve/main/en/en_US/lessac/high"
VOICE_SHA256 = {f"{VOICE}.onnx": "4cabf7c3a638017137f34a1516522032d4fe3f38228a843cc9b764ddcbcd9e09",
                f"{VOICE}.onnx.json": "db42b97d9859f257bc1561b8ed980e7fb2398402050a74ddd6cbec931a92412f"}
MAX_VOICE_BYTES = 130_000_000
HINDI_VOICE = "hi_IN-priyamvada-medium"             # spoken whenever a reply is written in Devanagari (the English voices cannot read it, nor this one English)
LENGTH_SCALE = 0.94                                 # slightly brisker than the default: sounds like a person who has somewhere to be
PLAY_TIMEOUT_S = 60


def voice_dir() -> Path:
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share") / "nova" / "models" / "voice"


def fetch_voice(opener=urllib.request.urlopen) -> Path:
    """One-time, explicit download (tools/fetch_voice_model.py). Each file is checked against a pinned hash."""
    dest = voice_dir()
    dest.mkdir(parents=True, exist_ok=True)
    for name, want in VOICE_SHA256.items():
        target = dest / name
        if target.is_file() and hashlib.sha256(target.read_bytes()).hexdigest() == want:
            continue
        with opener(urllib.request.Request(f"{BASE}/{name}", headers={"User-Agent": "NOVA/1.0"}), timeout=120) as r:
            data = r.read(MAX_VOICE_BYTES)
        if hashlib.sha256(data).hexdigest() != want:
            raise ValueError(f"Downloaded {name} does not match the expected checksum")
        tmp = target.with_suffix(target.suffix + ".part")
        tmp.write_bytes(data)
        tmp.replace(target)
    return dest


_MARKDOWN = re.compile(r"```.*?```|[*_`#>]+|\[([^\]]+)\]\([^)]+\)", re.S)
_URL = re.compile(r"https?://\S+|www\.\S+")
_SPOKEN = (("&", " and "), ("%", " percent"), ("~/", "the home folder, "), ("/", " slash "), ("→", " to "), ("—", ", "), ("–", ", "), ("…", "."),
           ("e.g.", "for example"), ("i.e.", "that is"), (" vs.", " versus"), ("TiB", " terabytes"), ("GiB", " gigabytes"), ("MiB", " megabytes"), ("KiB", " kilobytes"), ("TB", " terabytes"), ("GB", " gigabytes"), ("MB", " megabytes"), ("KB", " kilobytes"),
           ("°C", " degrees"), ("\u201c", ""), ("\u201d", ""))


_KEY_WORDS = {"ctrl": "control", "esc": "escape", "del": "delete", "cmd": "command", "win": "windows"}


def shortcuts_to_words(text: str) -> str:
    """"Ctrl+Shift+T" is spoken "control shift T", not "control plus shift plus T"; "Alt+F4" -> "alt F4"."""
    from assistant.llm import key_combos
    word = lambda k: _KEY_WORDS.get(k.lower(), k.lower() if len(k) > 1 and not k[1:].isdigit() else k)
    return key_combos(text, lambda keys: ", " + " ".join(word(k) for k in keys) + ",")


_DEVANAGARI = re.compile(r"[\u0900-\u097f]")


_OTHER_SCRIPTS = re.compile(r"[^\W\d_](?<![A-Za-z\u00c0-\u024f\u0900-\u097f])")   # letters that are neither Latin nor Devanagari


def only_english_or_hindi(text: str) -> str:
    """Words in any other script are dropped: the voices only know English and Hindi, and would garble them."""
    return re.sub(r"\s{2,}", " ", _OTHER_SCRIPTS.sub("", text)).strip()


def is_hindi(text: str) -> bool:
    """Is `text` written in Devanagari (mostly)? Such a reply is read by the Hindi voice; anything else by the English one."""
    letters = [c for c in text if c.isalpha()]
    return bool(letters) and sum(1 for c in letters if _DEVANAGARI.match(c)) / len(letters) > 0.4


def speech_text(text: str) -> str:
    """Make written text sound right when read aloud: no markdown, no raw web addresses, symbols and units spoken as words."""
    from assistant.llm import tidy_shortcuts
    text = _URL.sub("the link", _MARKDOWN.sub(lambda m: m.group(1) or " ", text))
    text = shortcuts_to_words(tidy_shortcuts(text)).replace("\n", ". ")
    for written, spoken in _SPOKEN:
        text = text.replace(written, spoken)
    text = re.sub(r"\s+([,.!?;:])", r"\1", re.sub(r"\s+", " ", text)).strip()
    return re.sub(r"([,.])(?:\s*[,.])+", lambda m: "." if "." in m.group(0) else ",", text)      # ", ," and ". ." left by the cleanups above


# ---- Kokoro: the more natural voice (Kokoro-82M, Apache-2.0, run locally through sherpa-onnx). It reads words, not digits, so numbers are spelled out first.
KOKORO = "kokoro-multi-lang-v1_0"
KOKORO_SPEAKER = 3                                   # af_heart: warm, friendly American female (NOVA_VOICE_ID or Settings -> voice_speaker picks another)
FEMALE_VOICES = {0: "alloy", 1: "aoede", 2: "bella", 3: "heart", 4: "jessica", 5: "kore", 6: "nicole", 7: "nova", 8: "river", 9: "sarah", 10: "sky",
                 20: "alice", 21: "emma", 22: "isabella", 23: "lily"}      # Kokoro multi-lang v1.0 speaker ids of the female voices (0-10 American, 20-23 British)


def speaker_id(env=os.environ) -> int:
    """The Kokoro voice she speaks with: NOVA_VOICE_ID, else the voice chosen in Settings, else af_heart. Always one of FEMALE_VOICES."""
    raw = str(env.get("NOVA_VOICE_ID", "")).strip()
    if not raw.isdigit():
        try:
            from core.db import Database
            from core.settings import Settings
            raw = str(Settings(Database()).get("voice_speaker") or "").strip()
        except Exception:                                    # noqa: BLE001 — no database just means the default voice
            raw = ""
    return int(raw) if raw.isdigit() and int(raw) in FEMALE_VOICES else KOKORO_SPEAKER
_ONES = ("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen").split()
_TENS = "_ _ twenty thirty forty fifty sixty seventy eighty ninety".split()


def _below_100(n: int) -> str:
    return _ONES[n] if n < 20 else _TENS[n // 10] + (f"-{_ONES[n % 10]}" if n % 10 else "")


def int_to_words(n: int) -> str:
    if n < 100:
        return _below_100(n)
    for size, name in ((10 ** 9, "billion"), (10 ** 6, "million"), (1000, "thousand"), (100, "hundred")):
        if n >= size:
            head, rest = divmod(n, size)
            return f"{int_to_words(head)} {name}" + (f" {int_to_words(rest)}" if rest else "")
    return str(n)


def _year(n: int) -> str:
    hi, lo = divmod(n, 100)
    if n % 1000 == 0 or 2000 <= n <= 2009:
        return int_to_words(n)
    return f"{int_to_words(hi)} {'hundred' if lo == 0 else ('oh ' + _ONES[lo] if lo < 10 else _below_100(lo))}"


def _time(m) -> str:
    hour, minute, tail = int(m.group(1)), int(m.group(2)), (m.group(3) or "").upper().replace(".", "")
    if minute == 0:
        return int_to_words(hour) + ("" if tail in ("AM", "PM") else " o'clock")
    return f"{int_to_words(hour)} {'oh ' + _ONES[minute] if minute < 10 else _below_100(minute)}"


def numbers_to_words(text: str) -> str:
    """"9:00 AM" -> "nine AM", "21 tasks" -> "twenty-one tasks", "3.5" -> "three point five", "2026" -> "twenty twenty-six"."""
    text = re.sub(r"\b(\d{1,2}):(\d{2})(?=\s*([AaPp]\.?[Mm]\.?)?)", _time, text)
    text = re.sub(r"(?<![\d.])\d+(?:\.\d+){2,}(?![\d.])", lambda m: " dot ".join(" ".join(_ONES[int(c)] for c in part) for part in m.group(0).split(".")), text)     # IP addresses, versions
    text = re.sub(r"\b(in|since|of|year|until|by|from|before|after|during|circa|january|february|march|april|may|june|july|august|september|october|november|december)\s+(1[1-9]\d{2}|20\d{2})\b(?!,\d)",
                  lambda m: f"{m.group(1)} {_year(int(m.group(2)))}", text, flags=re.I)         # a year is read before thousands separators go: "1,234" is never one
    text = re.sub(r"(?<=\d),(?=\d{3}\b)", "", text)
    text = re.sub(r"\b(\d+)\.(\d+)\b", lambda m: f"{int_to_words(int(m.group(1)))} point {' '.join(_ONES[int(c)] for c in m.group(2))}", text)
    text = re.sub(r"(\d)\s*%", r"\1 percent", text)
    return re.sub(r"\b\d{1,12}\b", lambda m: int_to_words(int(m.group(0))), text)


def kokoro_text(text: str) -> str:
    return numbers_to_words(speech_text(text))


def load_kokoro(directory):
    import sherpa_onnx
    d = Path(directory)
    lexicon = ",".join(str(d / f) for f in ("lexicon-gb-en.txt", "lexicon-us-en.txt") if (d / f).is_file())
    model = sherpa_onnx.OfflineTtsKokoroModelConfig(model=str(d / "model.onnx"), voices=str(d / "voices.bin"), tokens=str(d / "tokens.txt"),
                                                    data_dir=str(d / "espeak-ng-data"), lexicon=lexicon, lang="en-us")
    cfg = sherpa_onnx.OfflineTtsConfig(model=sherpa_onnx.OfflineTtsModelConfig(kokoro=model, num_threads=max(2, min(4, (os.cpu_count() or 4) - 2)), provider="cpu"), max_num_sentences=1)
    return sherpa_onnx.OfflineTts(cfg)


def synthesize_kokoro(tts, text: str, path: str, voice_id=None) -> float:
    audio = tts.generate(kokoro_text(text), sid=voice_id if voice_id is not None else speaker_id(), speed=1.0)
    import numpy as np
    pcm = (np.clip(np.asarray(audio.samples, dtype=np.float32), -1.0, 1.0) * 32767).astype("<i2").tobytes()
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(int(audio.sample_rate))
        w.writeframes(pcm)
    return len(audio.samples) / float(audio.sample_rate)


def synthesize_wav(voice, text: str, path: str) -> float:
    """Write `text` as speech to a WAV file and return its length in seconds."""
    try:
        from piper import SynthesisConfig
        config = SynthesisConfig(length_scale=LENGTH_SCALE)
    except ImportError:
        config = None
    with wave.open(path, "wb") as w:
        voice.synthesize_wav(speech_text(text), w, syn_config=config) if config else voice.synthesize_wav(speech_text(text), w)
    with wave.open(path, "rb") as r:
        return r.getnframes() / float(r.getframerate())


def pick_sink(run=subprocess.run, env=os.environ):
    """Where Nova's voice goes: a connected Bluetooth speaker/headset if there is one, otherwise the built-in speakers.
    PipeWire only lists a Bluetooth sink while the device is connected, so "is it listed" means "is it connected".
    NOVA_SINK=<sink name> forces a particular output. Returns the sink name, or None to use the system default."""
    override = env.get("NOVA_SINK", "").strip()
    if override:
        return override
    try:
        r = run(["pactl", "list", "short", "sinks"], capture_output=True, text=True, timeout=3)
    except (OSError, subprocess.TimeoutExpired):
        return None
    names = [c[1] for c in (l.split("\t") for l in r.stdout.splitlines()) if len(c) > 1] if r.returncode == 0 else []
    bluetooth = [n for n in names if n.startswith("bluez_output.")]
    if bluetooth:
        try:
            default = run(["pactl", "get-default-sink"], capture_output=True, text=True, timeout=3).stdout.strip()
        except (OSError, subprocess.TimeoutExpired):
            default = ""
        return default if default in bluetooth else bluetooth[0]     # two Bluetooth devices: keep the one the system already prefers
    builtin = [n for n in names if n.startswith("alsa_output.") and "hdmi" not in n.lower()]
    return builtin[0] if builtin else None


class Speaker:
    """speak(text) blocks until the sentence has been played. `engine` reports what is in use ("piper", "spd-say" or "silent")."""

    def __init__(self, voice_loader=None, run=subprocess.run, which=None, voice_path: Path | None = None, popen=subprocess.Popen, kokoro_loader=None):
        import shutil
        self._run, self._which, self._popen = run, which or shutil.which, popen
        self._lock, self._proc, self._cancel = threading.Lock(), None, threading.Event()
        self._voice, self._engine = None, "silent"
        self._hindi, self._hindi_tried = None, False             # the Hindi voice loads the first time a Devanagari reply needs it
        self._voice_loader, self._kokoro_loader, self._voice_path = voice_loader, kokoro_loader, voice_path
        self._player, self._loaded, self._load_lock = None, False, threading.Lock()   # the voice itself is loaded by the first sentence, and dropped by close()

    @property
    def engine(self) -> str:
        self._ensure()
        return self._engine

    def _ensure(self) -> None:
        with self._load_lock:
            if not self._loaded:
                self._load()
                self._loaded = True

    def close(self) -> None:
        """Free the voices (the conversation is over). The next sentence loads them again."""
        self.stop()
        with self._load_lock:
            self._voice, self._engine, self._hindi, self._hindi_tried, self._loaded = None, "silent", None, False, False

    def _load(self) -> None:
        base = self._voice_path or voice_dir()
        self._voice_base = base
        choice = os.environ.get("NOVA_VOICE", "").lower()
        order = (MEDIUM_VOICE, VOICE) if choice in ("light", "medium") else (VOICE, MEDIUM_VOICE)
        path = next((base / f"{v}.onnx" for v in order if (base / f"{v}.onnx").is_file()), base / f"{MEDIUM_VOICE}.onnx")
        player = self._which("pw-play") or self._which("paplay")
        self._player = player
        kokoro = base / KOKORO
        if player and choice not in ("light", "medium", "piper") and all((kokoro / f).is_file() for f in ("model.onnx", "voices.bin", "tokens.txt")):
            try:
                self._voice, self._engine = (self._kokoro_loader or load_kokoro)(kokoro), "kokoro"
            except Exception:                                    # noqa: BLE001 — sherpa-onnx missing / model damaged: Piper takes over
                self._voice = None
        if self._voice is None and player and path.is_file():
            try:
                loader = self._voice_loader or self._load_piper
                self._voice, self._engine = loader(path), "piper"
            except Exception:                                    # noqa: BLE001 — corrupt voice / piper missing: fall through
                self._voice = None
        if self._voice is None and self._which("spd-say") and self._spd_has_engine():
            self._engine = "spd-say"

    def _hindi_voice(self):
        """The Hindi Piper voice, or None when it is not installed (then Devanagari is simply not spoken: the English voices would only garble it)."""
        self._ensure()
        if not self._hindi_tried:
            self._hindi_tried = True
            path = self._voice_base / f"{HINDI_VOICE}.onnx"
            if self._player and path.is_file():
                try:
                    self._hindi = self._load_piper(path)
                except Exception:                                # noqa: BLE001 — a damaged voice file must not stop her speaking English
                    self._hindi = None
        return self._hindi

    @staticmethod
    def _load_piper(path: Path):
        from piper import PiperVoice
        return PiperVoice.load(str(path))

    def _spd_has_engine(self) -> bool:
        try:
            r = self._run(["spd-say", "-O"], capture_output=True, text=True, timeout=3)
        except (OSError, subprocess.TimeoutExpired):
            return False
        modules = [l.split()[0] for l in r.stdout.splitlines()[1:] if l.strip()]
        return any(m not in ("dummy", "NAME") for m in modules)

    @property
    def playing(self) -> bool:
        """Is sound coming out right now (as opposed to a sentence still being prepared)?"""
        with self._lock:
            return self._proc is not None

    def pause(self) -> None:
        """Freeze the sound at once (she is "talking" but silent); resume() carries on from the same word."""
        with self._lock:
            proc = self._proc
        if proc is not None:
            try:
                proc.send_signal(signal.SIGSTOP)
            except (OSError, ProcessLookupError):
                pass

    def resume(self) -> None:
        with self._lock:
            proc = self._proc
        if proc is not None:
            try:
                proc.send_signal(signal.SIGCONT)
            except (OSError, ProcessLookupError):
                pass

    def stop(self) -> None:
        """Silence her NOW: the sound that is playing is cut off, and anything not yet played is dropped. Safe from any thread, any time."""
        self._cancel.set()
        with self._lock:
            proc = self._proc
        if proc is not None:
            try:
                proc.send_signal(signal.SIGCONT)          # a frozen process cannot act on SIGTERM until it is woken
                proc.terminate()
            except (OSError, ProcessLookupError):
                pass

    def speak(self, text: str, voice_id=None) -> None:
        """`voice_id` (a Kokoro speaker) is used for this sentence only, as in a preview; otherwise the chosen voice."""
        text = only_english_or_hindi(text.strip())
        if not text:
            return
        self._cancel.clear()
        self._ensure()
        try:
            if is_hindi(text):
                return                                   # replies are English only: Devanagari is never spoken (no Hindi voice is loaded)
            if self.engine in ("piper", "kokoro"):
                self._speak_piper(text, voice_id=voice_id)
            elif self.engine == "spd-say":
                self._run(["spd-say", "--wait", text], capture_output=True, timeout=PLAY_TIMEOUT_S, stdin=subprocess.DEVNULL)
        except (OSError, subprocess.TimeoutExpired):
            pass

    def _play_argv(self, path: str) -> list:
        """The player command, aimed at the Bluetooth output when one is connected (checked every time: devices come and go)."""
        sink = pick_sink(self._run)
        if not sink:
            return [self._player, path]
        flag = "--target" if self._player.endswith("pw-play") else "--device"
        return [self._player, flag, sink, path]

    def _speak_piper(self, text: str, voice=None, engine=None, voice_id=None) -> None:
        fd, path = tempfile.mkstemp(suffix=".wav", prefix="nova-say-")
        os.close(fd)
        try:
            if (engine or self.engine) == "kokoro":
                synthesize_kokoro(voice or self._voice, text, path, voice_id)
            else:
                synthesize_wav(voice or self._voice, text, path)
            if self._cancel.is_set():                          # stopped while the sentence was still being made
                return
            proc = self._popen(self._play_argv(path), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            with self._lock:
                self._proc = proc
            if self._cancel.is_set():                          # stop() landed between the check and the start
                proc.terminate()
            try:
                proc.wait(timeout=PLAY_TIMEOUT_S)
            except subprocess.TimeoutExpired:
                proc.kill()
            finally:
                with self._lock:
                    self._proc = None
        finally:
            Path(path).unlink(missing_ok=True)
