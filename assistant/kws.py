"""Pass 1 of the wake gate, after Apple's "Hey Siri" design: a tiny always-cheap detector decides "might that have been Hey Nova?", and only then is
the speech model asked to confirm and to hear the request. Whisper no longer transcribes every sound in the room.

How it works (the openWakeWord pipeline, run locally with onnxruntime + numpy, nothing else):
  audio -> mel spectrogram -> a small pretrained speech-embedding network (96 numbers every 80 ms)
        -> the last CONTEXT embeddings (about 1.3 s) -> a small trained classifier (numpy) -> "Hey Nova" score 0..1

The classifier is trained by tools/wake/ on synthetic speech; the two ONNX feature models are downloaded once (tools/wake/fetch_features.py).
The same code builds the training features and runs live, so what was trained is exactly what is served. Without the model files `load()` returns
None and NOVA keeps its previous behaviour (Whisper as the gate)."""
import os
from pathlib import Path

import numpy as np

RATE = 16000
MEL_HOP = 160                       # samples per mel frame (10 ms)
EMB_WINDOW, EMB_STRIDE, EMB_DIM = 76, 8, 96   # mel frames per embedding, their step (80 ms), and the embedding size
CONTEXT = 16                        # embeddings per decision: 16 x 80 ms = 1.28 s, enough for "Hey Nova" plus a little lead-in
EMB_STEP_S = EMB_STRIDE * MEL_HOP / RATE
LEAD_PAD_S = 1.4                    # silence placed before a segment so its very first words have a full window of context
PHRASE_LEAD_S = 2.2                 # how far before the score's peak the speech model starts listening (the whole phrase, plus the lead-in)
DEFAULT_THRESHOLD = 0.5
MAX_THRESHOLD = 0.6                 # the trained threshold (0.8) missed calls from across the room (logged scores 0.74-0.79); a false alarm here only costs one Whisper check
NORMAL_PEAK, MAX_GAIN = 16000.0, 40.0          # speech is scaled to this peak (of 32767), by at most this factor
WEIGHTS_FILE = "hey_nova.npz"


def model_dir() -> Path:
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share") / "nova" / "models" / "wake"


class WakeFeatures:
    """Audio -> speech embeddings, with the two openWakeWord ONNX models (melspectrogram.onnx, embedding_model.onnx)."""

    def __init__(self, directory=None):
        import onnxruntime as ort
        d = Path(directory) if directory else model_dir()
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = opts.inter_op_num_threads = 1
        make = lambda name: ort.InferenceSession(str(d / name), sess_options=opts, providers=["CPUExecutionProvider"])   # noqa: E731
        self._mel, self._emb = make("melspectrogram.onnx"), make("embedding_model.onnx")
        self._mel_in, self._emb_in = self._mel.get_inputs()[0].name, self._emb.get_inputs()[0].name

    def embeddings(self, samples: np.ndarray) -> np.ndarray:
        """`samples`: 16 kHz mono, int16 values (as float or int). Returns (n, 96): one embedding per 80 ms once 0.76 s have been heard."""
        mel = self._mel.run(None, {self._mel_in: np.asarray(samples, dtype=np.float32)[None]})[0]
        mel = np.squeeze(mel).reshape(-1, mel.shape[-1]) / 10.0 + 2.0
        n = (len(mel) - EMB_WINDOW) // EMB_STRIDE + 1
        if n <= 0:
            return np.zeros((0, EMB_DIM), dtype=np.float32)
        batch = np.stack([mel[i * EMB_STRIDE:i * EMB_STRIDE + EMB_WINDOW] for i in range(n)])[..., None].astype(np.float32)
        return np.asarray(self._emb.run(None, {self._emb_in: batch})[0], dtype=np.float32).reshape(n, EMB_DIM)


def windows(emb: np.ndarray) -> np.ndarray:
    """Every run of CONTEXT consecutive embeddings, flattened: (m, CONTEXT*96). Row r ends at embedding r + CONTEXT - 1."""
    m = len(emb) - CONTEXT + 1
    if m <= 0:
        return np.zeros((0, CONTEXT * EMB_DIM), dtype=np.float32)
    return np.stack([emb[i:i + CONTEXT].reshape(-1) for i in range(m)])


def window_end_s(row: int) -> float:
    """Seconds (from the start of the audio the embeddings were made from) at which the window in `row` ends."""
    return ((row + CONTEXT - 1) * EMB_STRIDE + EMB_WINDOW) * MEL_HOP / RATE


def padded(samples) -> np.ndarray:
    """What the feature network is given for a stretch of speech: loudness evened out (a quiet mic and a loud one look alike; the gain is capped, so
    near-silence is never blown up into "speech") and LEAD_PAD_S of silence in front. Training uses this too."""
    x = np.asarray(samples, dtype=np.float32)
    peak = float(np.abs(x).max()) if len(x) else 0.0
    if peak > 50:
        x = x * min(NORMAL_PEAK / peak, MAX_GAIN)
    return np.concatenate([np.zeros(int(LEAD_PAD_S * RATE), dtype=np.float32), x])


class WakeClassifier:
    """One hidden layer, in numpy: score = sigmoid(relu(((x - mean) / std) @ w1 + b1) @ w2 + b2)."""

    def __init__(self, mean, std, w1, b1, w2, b2, threshold=DEFAULT_THRESHOLD):
        self.mean, self.std, self.w1, self.b1, self.w2, self.b2, self.threshold = mean, std, w1, b1, w2, b2, float(threshold)

    @classmethod
    def load(cls, path):
        z = np.load(path)
        return cls(z["mean"], z["std"], z["w1"], z["b1"], z["w2"], z["b2"], float(z["threshold"]))

    def save(self, path) -> None:
        np.savez(path, mean=self.mean, std=self.std, w1=self.w1, b1=self.b1, w2=self.w2, b2=self.b2, threshold=np.float32(self.threshold))

    def score(self, rows: np.ndarray) -> np.ndarray:
        if not len(rows):
            return np.zeros(0, dtype=np.float32)
        hidden = np.maximum(((rows - self.mean) / self.std) @ self.w1 + self.b1, 0.0)
        return (1.0 / (1.0 + np.exp(-np.clip(hidden @ self.w2 + self.b2, -30, 30)))).reshape(-1)


class KeywordSpotter:
    def __init__(self, features, classifier, threshold=None):
        self._features, self._classifier = features, classifier
        self.threshold = classifier.threshold if threshold is None else threshold
        self.last_score = 0.0                        # the best score of the most recent find(): logged, so the threshold can be tuned from real use

    @classmethod
    def load(cls, directory=None):
        """The spotter, or None when its model files or onnxruntime are missing (listening then works as before, with Whisper as the gate)."""
        d = Path(directory) if directory else model_dir()
        try:
            override = os.environ.get("NOVA_KWS_THRESHOLD")
            classifier = WakeClassifier.load(d / WEIGHTS_FILE)
            return cls(WakeFeatures(d), classifier, float(override) if override else min(classifier.threshold, MAX_THRESHOLD))
        except Exception:                            # noqa: BLE001 — a missing optional model must never stop listening
            return None

    def scores(self, pcm: bytes) -> np.ndarray:
        """"Hey Nova" score for every 80 ms position of `pcm` (16 kHz, 16-bit little-endian); index r ends at window_end_s(r) - LEAD_PAD_S."""
        return self._classifier.score(windows(self._features.embeddings(padded(np.frombuffer(pcm, dtype="<i2")))))

    def find(self, pcm: bytes):
        """None when the speech holds no "Hey Nova"; otherwise the sample (in `pcm`) to start listening from: shortly before the phrase."""
        scores = self.scores(pcm)
        self.last_score = float(scores.max()) if len(scores) else 0.0
        if self.last_score < self.threshold:
            return None
        end_s = window_end_s(int(scores.argmax())) - LEAD_PAD_S
        return max(0, int((end_s - PHRASE_LEAD_S) * RATE))


class RollingSpotter:
    """Listens for her name in the last few seconds of audio all the time, whatever the speech detector made of it. The detector opens a sentence late
    (or not at all) under noise and music, and the noise filter eats the first word after a silence, so a call that starts "Nova ..." could lose its Nova
    before the keyword spotter ever saw it. This sees the raw stream, and hands back the recent audio so the sentence can be rebuilt from it.

    Cheap by construction: nothing is evaluated unless something speech-like was heard lately (`active`), and then only every EVERY_S of audio."""
    WINDOW_S, EVERY_S, COOLDOWN_S = 2.6, 0.6, 2.0

    def __init__(self, spotter):
        self._spotter, self._ring, self._clock, self._since, self._mute_until = spotter, bytearray(), 0.0, 0.0, 0.0
        self.last_score = 0.0

    def reset(self) -> None:
        self._ring, self._since = bytearray(), 0.0

    def recent(self) -> bytes:
        return bytes(self._ring)

    def feed(self, chunk: bytes, active: bool) -> bool:
        """True when her name was just heard in the recent audio (at most once per COOLDOWN_S)."""
        seconds = len(chunk) / 2 / RATE
        self._clock += seconds
        self._since += seconds
        self._ring += chunk
        del self._ring[:max(0, len(self._ring) - int(self.WINDOW_S * RATE) * 2)]
        if self._since < self.EVERY_S or not active or self._clock < self._mute_until:
            return False
        self._since = 0.0
        scores = self._spotter.scores(bytes(self._ring))
        self.last_score = float(scores.max()) if len(scores) else 0.0
        if self.last_score < self._spotter.threshold:
            return False
        self._mute_until = self._clock + self.COOLDOWN_S
        return True
