"""Only the owner's voice is obeyed. A small speaker-embedding model (WeSpeaker ResNet34, 26 MB, ~60 ms per clip) turns speech into a 256-number
voiceprint; the owner's is averaged from a few recorded sentences (tools/enroll_voice.py or Settings → Voice) and every spoken request is compared with it."""
from __future__ import annotations

import os
import subprocess
from pathlib import Path

import numpy as np

RATE = 16000
SETTING = "owner_voice_only"                      # "1": only the enrolled voice is obeyed
MODEL_FILE = "wespeaker_en_voxceleb_resnet34_LM.onnx"
MODEL_URL = "https://github.com/k2-fsa/sherpa-onnx/releases/download/speaker-recongition-models/" + MODEL_FILE
MODEL_SHA256 = "e9848563da86f263117134dfd7ad63c92355b37de492b55e325400c9d9c39012"
DEFAULT_THRESHOLD = 0.45                          # cosine similarity; same speaker usually 0.55-0.8, a different one below 0.35 (NOVA_VOICE_THRESHOLD to tune)
MIN_VERIFY_S = 0.8                                # shorter than this a voiceprint is unreliable: only trusted inside a conversation the owner already started
SENTENCES = ("Hey Nova, what is the weather like today.", "Hey Nova, open the browser and search for something.",
             "Hey Nova, set the volume to forty percent.", "Hey Nova, play some music and tell me the time.",
             "Hey Nova, remind me about my meeting tomorrow.", "Hey Nova, take a screenshot and open my downloads folder.")
RECORD_S = 6


def data_dir() -> Path:
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share") / "nova"


def model_path() -> Path:
    return data_dir() / "models" / "speaker" / MODEL_FILE


def print_path() -> Path:
    return data_dir() / "voiceprint.npy"


def threshold() -> float:
    try:
        return float(os.environ.get("NOVA_VOICE_THRESHOLD", DEFAULT_THRESHOLD))
    except ValueError:
        return DEFAULT_THRESHOLD


def _unit(v) -> np.ndarray:
    v = np.asarray(v, dtype=np.float32)
    n = float(np.linalg.norm(v))
    return v / n if n else v


class Embedder:
    """16 kHz mono 16-bit PCM in, unit-length voiceprint out."""

    def __init__(self, model: Path | None = None, extractor=None):
        if extractor is None:
            import sherpa_onnx
            cfg = sherpa_onnx.SpeakerEmbeddingExtractorConfig(model=str(model or model_path()), num_threads=1)
            extractor = sherpa_onnx.SpeakerEmbeddingExtractor(cfg)
        self._ex = extractor

    def __call__(self, pcm: bytes) -> np.ndarray:
        audio = np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768.0
        stream = self._ex.create_stream()
        stream.accept_waveform(RATE, audio)
        stream.input_finished()
        return _unit(self._ex.compute(stream))


def enrol(embed, clips) -> tuple[np.ndarray, list[float]]:
    """(the owner's voiceprint, how close each clip is to it). At least two usable clips."""
    vectors = [embed(c) for c in clips if len(c) >= int(RATE * 1.5) * 2]
    if len(vectors) < 2:
        raise ValueError("Not enough speech was recorded: speak the sentences clearly")
    owner = _unit(np.mean(vectors, axis=0))
    return owner, [float(v @ owner) for v in vectors]


def save(owner: np.ndarray, path: Path | None = None) -> None:
    path = path or print_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp.npy")
    np.save(tmp, owner)
    os.replace(tmp, path)


def enrolled(path: Path | None = None) -> bool:
    return (path or print_path()).is_file()


def forget(path: Path | None = None) -> None:
    (path or print_path()).unlink(missing_ok=True)


class VoiceGate:
    def __init__(self, embed, owner: np.ndarray, limit: float | None = None):
        self._embed, self._owner = embed, _unit(owner)
        self.limit = threshold() if limit is None else limit
        self.last_score = 0.0

    def score(self, pcm: bytes) -> float:
        self.last_score = float(self._embed(pcm) @ self._owner)
        return self.last_score

    def is_owner(self, pcm: bytes) -> bool:
        try:
            return self.score(pcm) >= self.limit
        except Exception:                                          # noqa: BLE001 — a clip the model cannot read is not the owner's
            return False

    @classmethod
    def load(cls, wanted: bool):
        """The gate when it is switched on and set up, else None (everyone is heard, as before). Never raises."""
        if not wanted or not enrolled() or not model_path().is_file():
            return None
        try:
            return cls(Embedder(), np.load(print_path()))
        except Exception:                                          # noqa: BLE001 — damaged print or missing sherpa-onnx
            return None


def wanted() -> bool:
    try:
        from core.db import Database
        from core.settings import Settings
        return Settings(Database()).get(SETTING) == "1"
    except Exception:                                              # noqa: BLE001
        return False


def record(source: str, seconds: int = RECORD_S, run=subprocess.run) -> bytes:
    done = run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-f", "pulse", "-i", source, "-t", str(seconds), "-ac", "1", "-ar", str(RATE), "-f", "s16le", "-"],
               capture_output=True, timeout=seconds + 10, check=True)
    return done.stdout


def enrol_from_mic(source: str = "", clips: int = len(SENTENCES), say=print, run=subprocess.run, embed=None) -> dict:
    """Record the sentences (blocking), save the voiceprint. {"ok", "scores", "message"}."""
    if not model_path().is_file():
        return {"ok": False, "scores": [], "message": "The voice model is not installed: run tools/fetch_speaker_model.py"}
    if not source:
        from assistant.mic import pick_source
        source = pick_source()[0]
    embed = embed or Embedder()
    audio = []
    for i, sentence in enumerate(SENTENCES[:clips], 1):
        say(f"{i}/{clips}: say  “{sentence}”")
        audio.append(record(source, RECORD_S, run))
    try:
        owner, scores = enrol(embed, audio)
    except ValueError as e:
        return {"ok": False, "scores": [], "message": str(e)}
    save(owner)
    return {"ok": True, "scores": [round(s, 2) for s in scores], "message": "Saved"}
