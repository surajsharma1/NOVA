"""Voice activity detection for the live listener: decides, 32 ms at a time, whether someone is *speaking* (not
just whether it is loud), so traffic, keyboards, music beds and fans are never uploaded for transcription.

Silero VAD (a small neural net, run locally through onnxruntime) is used when its model file is present;
otherwise a numpy detector based on level-over-noise-floor and speech-band energy takes over, so listening
always works. Nothing here touches the network."""
import hashlib
import os
import urllib.request
from collections import deque
from pathlib import Path

RATE = 16000
WIN = 512                           # Silero's frame at 16 kHz = 32 ms
WIN_S = WIN / RATE
MODEL_URL = "https://raw.githubusercontent.com/snakers4/silero-vad/master/src/silero_vad/data/silero_vad.onnx"
MODEL_SHA256 = "1a153a22f4509e292a94e67d6f9b85e8deb25b4988682b7e174c65279d8788e3"


def model_path() -> Path:
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share") / "nova" / "models" / "silero_vad.onnx"


def fetch_model(opener=urllib.request.urlopen) -> Path:
    """One-time, explicit download (tools/fetch_vad_model.py). The file is checked against a pinned hash."""
    dest = model_path()
    with opener(urllib.request.Request(MODEL_URL, headers={"User-Agent": "NOVA/1.0"}), timeout=60) as r:
        data = r.read(10_000_000)
    if hashlib.sha256(data).hexdigest() != MODEL_SHA256:
        raise ValueError("Downloaded VAD model does not match the expected checksum")
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(".part")
    tmp.write_bytes(data)
    tmp.replace(dest)
    return dest


class SileroVad:
    """Speech probability (0..1) for one 512-sample frame. Keeps the model's recurrent state between frames,
    so use one instance per audio stream."""
    CTX = 64

    def __init__(self, path: Path):
        import numpy as np
        import onnxruntime as ort
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = opts.inter_op_num_threads = 1
        self._np = np
        self._s = ort.InferenceSession(str(path), sess_options=opts, providers=["CPUExecutionProvider"])
        self.reset()

    def reset(self):
        np = self._np
        self._state = np.zeros((2, 1, 128), dtype=np.float32)
        self._ctx = np.zeros((1, self.CTX), dtype=np.float32)

    def prob(self, frame) -> float:
        np = self._np
        x = np.concatenate([self._ctx, frame.reshape(1, -1).astype(np.float32)], axis=1)
        out, self._state = self._s.run(None, {"input": x, "state": self._state, "sr": np.array(RATE, dtype=np.int64)})
        self._ctx = x[:, -self.CTX:]
        return float(out[0][0])


class EnergyVad:
    """Fallback without any model: a frame counts as speech when it is clearly above the room's own noise floor
    AND most of its energy sits in the voice band (200-3800 Hz), which rejects hum, hiss and low rumble."""

    def __init__(self):
        import numpy as np
        self._np = np
        self._win = np.hanning(WIN).astype(np.float32)
        freqs = np.fft.rfftfreq(WIN, 1 / RATE)
        self._band = (freqs >= 200) & (freqs <= 3800)
        self.reset()

    def reset(self):
        self._floor = 0.004

    def prob(self, frame) -> float:
        np = self._np
        x = frame.astype(np.float32)
        level = float(np.sqrt(np.mean(x * x)))
        self._floor = min(level, self._floor * 1.01 + 1e-5) if level < self._floor * 4 else self._floor * 1.002
        self._floor = max(self._floor, 0.0008)
        spec = np.abs(np.fft.rfft(x * self._win)) ** 2
        total = float(spec.sum()) + 1e-12
        voice = float(spec[self._band].sum()) / total
        snr = level / self._floor
        return float(np.clip((snr - 2.0) / 4.0, 0.0, 1.0) * np.clip((voice - 0.4) / 0.4, 0.0, 1.0)) if level > 0.006 else 0.0


def make_vad(path: Path | None = None):
    """Silero when onnxruntime and the model are available, else the numpy detector. Returns (vad, name)."""
    p = path or model_path()
    if p.is_file():
        try:
            return SileroVad(p), "silero"
        except Exception:   # missing onnxruntime, corrupt model, ... never break listening
            pass
    return EnergyVad(), "energy"


class VadSegmenter:
    """PCM in, complete speech segments out. Same contract as transcribe.Segmenter.

    - speech must last at least `onset` seconds (150 ms) before a segment opens, so clicks and coughs never start one
    - a short pre-roll is kept, so the first word is never clipped
    - the segment closes after `end_silence` seconds of non-speech, or at `max_s`
    - `speaking` / `prob` expose the live state for the level meter"""

    def __init__(self, vad=None, on=0.5, off=0.35, onset=0.15, end_silence=0.7, min_speech=0.4, max_s=20, preroll=0.3):
        self.vad = vad or make_vad()[0]
        self.on, self.off, self.onset, self.end, self.min, self.max = on, off, onset, end_silence, min_speech, max_s
        self._pre = deque(maxlen=max(1, round(preroll / WIN_S)))
        self._buf = b""
        self.prob, self.speaking = 0.0, False
        self._seg, self._run, self._silent, self._speech = [], 0, 0.0, 0.0

    def snapshot(self) -> bytes:
        """The speech heard so far in the segment still being spoken ("" when nobody is talking): lets a partial transcript be made early."""
        return b"".join(self._seg) if self.speaking else b""

    def adopt(self, pcm: bytes) -> None:
        """Open a segment (or stretch the one open back in time) with audio the detector did not take but something else recognised as speech: it then runs on
        until the usual silence ends it. `pcm` ends at the present moment."""
        n = WIN * 2
        pcm = pcm[:max(0, len(pcm) - len(self._buf))]              # what is still waiting in the buffer will be fed in a moment
        chunks = [pcm[i:i + n] for i in range(0, len(pcm) - n + 1, n)]
        if self.speaking and len(chunks) <= len(self._seg):
            return
        self._seg, self.speaking, self._silent = chunks, True, 0.0
        self._speech, self._run = max(self._speech, len(chunks) * WIN_S), 0

    def feed(self, pcm: bytes):
        import numpy as np
        self._buf += pcm
        n = WIN * 2
        while len(self._buf) >= n:
            raw, self._buf = self._buf[:n], self._buf[n:]
            p = self.vad.prob(np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0)
            self.prob = p
            if not self.speaking:
                self._pre.append(raw)
                self._run = self._run + 1 if p >= self.on else 0
                if self._run * WIN_S >= self.onset:
                    self.speaking, self._seg = True, list(self._pre)
                    self._speech, self._silent = self._run * WIN_S, 0.0
                continue
            self._seg.append(raw)
            if p >= self.off:
                self._speech, self._silent = self._speech + WIN_S, 0.0
            else:
                self._silent += WIN_S
            ended = self._silent >= self.end
            if ended or len(self._seg) * WIN_S >= self.max:
                seg, spoke = b"".join(self._seg), self._speech
                self._seg, self._speech, self._silent = [], 0.0, 0.0
                if ended:                       # a length cut mid-sentence keeps going without waiting for a new onset
                    self._run, self.speaking = 0, False
                    self._pre.clear()
                if spoke >= self.min:
                    yield seg
