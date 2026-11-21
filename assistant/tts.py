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

VOICE = "en_US-lessac-high"                        # the high-quality voice; the medium one is still used if it is the only one installed
FALLBACK_VOICES = ("en_US-lessac-medium",)
BASE = "https://huggingface.co/rhasspy/piper-voices/resolve/main/en/en_US/lessac/high"
VOICE_SHA256 = {f"{VOICE}.onnx": "4cabf7c3a638017137f34a1516522032d4fe3f38228a843cc9b764ddcbcd9e09",
                f"{VOICE}.onnx.json": "db42b97d9859f257bc1561b8ed980e7fb2398402050a74ddd6cbec931a92412f"}
MAX_VOICE_BYTES = 130_000_000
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


def speech_text(text: str) -> str:
    """Make written text sound right when read aloud: no markdown, no raw web addresses, symbols and units spoken as words."""
    text = _URL.sub("the link", _MARKDOWN.sub(lambda m: m.group(1) or " ", text))
    for written, spoken in _SPOKEN:
        text = text.replace(written, spoken)
    return re.sub(r"\s+([,.!?;:])", r"\1", re.sub(r"\s+", " ", text)).strip()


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

    def __init__(self, voice_loader=None, run=subprocess.run, which=None, voice_path: Path | None = None, popen=subprocess.Popen):
        import shutil
        self._run, self._which, self._popen = run, which or shutil.which, popen
        self._lock, self._proc, self._cancel = threading.Lock(), None, threading.Event()
        self._voice, self.engine = None, "silent"
        base = voice_path or voice_dir()
        path = next((base / f"{v}.onnx" for v in (VOICE, *FALLBACK_VOICES) if (base / f"{v}.onnx").is_file()), base / f"{VOICE}.onnx")
        player = self._which("pw-play") or self._which("paplay")
        self._player = player
        if player and path.is_file():
            try:
                loader = voice_loader or self._load_piper
                self._voice, self.engine = loader(path), "piper"
            except Exception:                                    # noqa: BLE001 — corrupt voice / piper missing: fall through
                self._voice = None
        if self._voice is None and self._which("spd-say") and self._spd_has_engine():
            self.engine = "spd-say"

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

    def speak(self, text: str) -> None:
        text = text.strip()
        if not text:
            return
        self._cancel.clear()
        try:
            if self.engine == "piper":
                self._speak_piper(text)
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

    def _speak_piper(self, text: str) -> None:
        fd, path = tempfile.mkstemp(suffix=".wav", prefix="nova-say-")
        os.close(fd)
        try:
            synthesize_wav(self._voice, text, path)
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
