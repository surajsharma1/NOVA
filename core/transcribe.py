"""Live transcription of the call (system sound = 'Them', microphone = 'Me') and mic dictation.
Audio is captured with ffmpeg, split into speech segments locally, and each segment is sent to YOUR
chosen speech-to-text provider (default Groq Whisper). Silence is never uploaded."""
import io
import json
import queue
import subprocess
import threading
import time
import urllib.error
import urllib.request
import uuid
import wave
from urllib.parse import urlparse

from core.ai import UA, AiError, PROVIDERS, _http_error, check_base
from core.questions import is_question
from core.vad import VadSegmenter, make_vad
from core.deps import resolve

RATE = 16000
FRAME = RATE * 2 * 3 // 10          # 0.3 s of 16-bit mono
MAX_SEGMENT_S = 20


def wav_bytes(pcm: bytes, rate: int = RATE) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(rate)
        w.writeframes(pcm)
    return buf.getvalue()


def normalize(pcm: bytes, target=0.8, max_gain=20.0) -> bytes:
    """Bring a quiet segment up to a level the speech model hears well (never clips, never boosts more than 20x)."""
    import numpy as np
    x = np.frombuffer(pcm, dtype="<i2")
    peak = int(np.abs(x).max()) if len(x) else 0
    if peak <= 0:
        return pcm
    gain = min(max_gain, target * 32767 / peak)
    return pcm if gain <= 1.05 else np.clip(x.astype(np.float32) * gain, -32768, 32767).astype("<i2").tobytes()


def rms(pcm: bytes) -> float:
    import numpy as np
    x = np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768.0
    return float(np.sqrt(np.mean(x * x))) if len(x) else 0.0


class Segmenter:
    """Feed PCM; get complete speech segments (bytes) when a pause follows speech."""

    def __init__(self, threshold=0.012, end_silence=0.9, min_speech=0.5, max_s=MAX_SEGMENT_S):
        self.th, self.end, self.min, self.max = threshold, end_silence, min_speech, max_s
        self._buf, self._seg, self._silent, self._speech = b"", [], 0.0, 0.0
        self._floor = 0.0                                     # quietest recent level: the room/line noise

    def feed(self, pcm: bytes):
        self._buf += pcm
        while len(self._buf) >= FRAME:
            frame, self._buf = self._buf[:FRAME], self._buf[FRAME:]
            dur = len(frame) / 2 / RATE
            level = rms(frame)
            self._floor = min(level, self._floor * 1.02 + 1e-5)
            if level >= min(self.th, max(0.003, self._floor * 3 + 0.002)):   # quiet calls still count; steady noise raises the bar
                self._seg.append(frame); self._speech += dur; self._silent = 0.0
            elif self._seg:
                self._seg.append(frame); self._silent += dur
            if self._seg and (self._silent >= self.end or self._speech + self._silent >= self.max):
                seg = b"".join(self._seg)
                spoke = self._speech
                self._seg, self._speech, self._silent = [], 0.0, 0.0
                if spoke >= self.min:
                    yield seg


def _multipart(fields: dict, filename: str, data: bytes):
    b = uuid.uuid4().hex
    parts = [f'--{b}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode() for k, v in fields.items()]
    parts.append(f'--{b}\r\nContent-Disposition: form-data; name="file"; filename="{filename}"\r\n'
                 f"Content-Type: audio/wav\r\n\r\n".encode() + data + b"\r\n")
    parts.append(f"--{b}--\r\n".encode())
    return b"".join(parts), f"multipart/form-data; boundary={b}"


class SttClient:
    def __init__(self, base: str, key: str, model: str, language: str = "", opener=urllib.request.urlopen):
        self.base, self.key, self.model, self.language, self._open = base, key, model, language, opener

    def transcribe(self, wav: bytes) -> str:
        fields = {"model": self.model, "response_format": "json", "temperature": "0"}
        fields["language"] = self.language if self.language in ("en", "hi") else "en"
        body, ctype = _multipart(fields, "speech.wav", wav)
        req = urllib.request.Request(f"{self.base}/audio/transcriptions", data=body, method="POST",
                                     headers={"Content-Type": ctype, "Authorization": f"Bearer {self.key}", "User-Agent": UA})
        try:
            with self._open(req, timeout=60) as r:
                return str(json.loads(r.read(1_000_000)).get("text", "")).strip()
        except urllib.error.HTTPError as e:
            raise _http_error(e.code, e.read(2000).decode(errors="replace"))
        except (urllib.error.URLError, TimeoutError, OSError):
            raise AiError("network", f"Could not reach {urlparse(self.base).hostname} for transcription")
        except ValueError:
            raise AiError("bad", "Unreadable transcription response")


def make_stt(cfg: dict, secrets, opener=urllib.request.urlopen, resolver=None) -> SttClient:
    pid = cfg["stt"]["provider"]
    key = secrets.get(f"key:{pid}")
    if not key:
        raise AiError("auth", f"Add a {PROVIDERS[pid]['name']} API key for speech-to-text (Assistant → Setup)")
    base = check_base(cfg["customBase"]) if pid == "custom" else PROVIDERS[pid]["base"]
    model = resolver.stt_model(cfg) if resolver else (cfg["stt"].get("model") or "whisper-large-v3-turbo")
    return SttClient(base, key, model, cfg["stt"].get("language", ""), opener)


class TranscriptBuffer:
    def __init__(self):
        self._lines, self._lock, self._listeners = [], threading.Lock(), []

    def subscribe(self, callback) -> None:
        """`callback(line)` runs for every new line as it is added (on the thread that transcribed it)."""
        self._listeners.append(callback)

    def add(self, speaker: str, text: str):
        if text.strip():
            line = {"t": time.strftime("%H:%M:%S"), "speaker": speaker, "text": text.strip(),
                    "question": speaker == "Them" and is_question(text)}
            with self._lock:
                self._lines.append(line)
                del self._lines[:-400]
            for callback in self._listeners:
                callback(dict(line))

    def lines(self, since: int = 0) -> list:
        with self._lock:
            return list(self._lines[since:])

    def total(self) -> int:
        return len(self._lines)

    def tail(self, max_chars: int) -> str:
        with self._lock:
            out, n = [], 0
            for ln in reversed(self._lines):
                row = f"{ln['speaker']}: {ln['text']}"
                n += len(row) + 1
                if n > max_chars:
                    break
                out.append(row)
        return "\n".join(reversed(out))

    def clear(self):
        with self._lock:
            self._lines = []


def denoise_filter(rnnoise_model=None) -> str:
    """Cleanup for a microphone: drop rumble below the voice, then suppress steady background noise (fans, hiss,
    traffic). Uses RNNoise (neural) when its model file is installed at ~/.local/share/nova/models/rnnoise.rnnn."""
    from pathlib import Path
    model = Path(rnnoise_model) if rnnoise_model else Path.home() / ".local/share/nova/models/rnnoise.rnnn"
    chain = ["highpass=f=90"]
    chain.append(f"arnndn=m={model}" if model.is_file() else "afftdn=nf=-30:tn=1")
    return ",".join(chain)


def capture_cmd(source: str, denoise: bool = False) -> list:
    """`denoise` is for microphones only: the other side of a call (system sound) is already clean digital audio,
    and filtering it would only damage speech. The VAD handles music and effects there."""
    af = ["-af", denoise_filter()] if denoise else []
    return [resolve("ffmpeg"), "-hide_banner", "-loglevel", "error", "-fflags", "nobuffer", "-f", "pulse", "-i", source,
            *af, "-ac", "1", "-ar", str(RATE), "-f", "s16le", "-"]


class Listener:
    """One audio source -> segments -> STT -> transcript. Reading and uploading are on separate threads
    so a slow network call never makes us drop audio."""

    def __init__(self, source, speaker, stt, buffer, popen=subprocess.Popen, segmenter=None, denoise=False):
        self.source, self.speaker, self.stt, self.buffer, self._popen, self.denoise = source, speaker, stt, buffer, popen, denoise
        self.level, self.heard = 0.0, 0.0       # live volume (0..1, smoothed) and when speech was last picked up
        self.seg, self.error, self._stop, self._q, self._proc = segmenter or Segmenter(), "", threading.Event(), queue.Queue(8), None

    def start(self):
        try:
            self._proc = self._popen(capture_cmd(self.source, self.denoise), stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                     stdin=subprocess.DEVNULL)
        except OSError:
            self.error = "ffmpeg is not available"
            return
        threading.Thread(target=self._read, daemon=True, name=f"listen-{self.speaker}").start()
        threading.Thread(target=self._upload, daemon=True, name=f"stt-{self.speaker}").start()

    def _read(self):
        try:
            while not self._stop.is_set():
                chunk = self._proc.stdout.read(4096)
                if not chunk:
                    self.error = self.error or "Audio capture ended"
                    break
                self.level = max(rms(chunk), self.level * 0.8)
                for seg in self.seg.feed(chunk):
                    self.heard = time.time()
                    try:
                        self._q.put_nowait(seg)
                    except queue.Full:
                        pass  # drop rather than lag behind the conversation
        finally:
            self._q.put(None)

    def _upload(self):
        while True:
            seg = self._q.get()
            if seg is None or self._stop.is_set():
                return
            try:
                self.buffer.add(self.speaker, self.stt.transcribe(wav_bytes(normalize(seg))))
                self.error = ""
            except AiError as e:
                self.error = str(e)
                if e.kind == "auth":
                    self._stop.set()
                    return

    def alive(self) -> bool:
        return not self._stop.is_set() and self._proc is not None and self._proc.poll() is None

    def stop(self):
        self._stop.set()
        if self._proc:
            try:
                self._proc.terminate()
            except OSError:
                pass


class ListenService:
    def __init__(self, make_stt_fn, devices_fn, buffer: TranscriptBuffer, popen=subprocess.Popen, segmenter_factory=None):
        self._make_stt, self._devices, self.buffer, self._popen = make_stt_fn, devices_fn, buffer, popen
        self._segmenter = segmenter_factory or (lambda: VadSegmenter(make_vad()[0]))    # one VAD per stream: it keeps state
        self._ls, self._lock = {}, threading.Lock()

    def start(self, them: bool = True, me: bool = False) -> None:
        stt, dev = self._make_stt(), self._devices()
        self.stop()
        with self._lock:
            sources = [("system" if i == 0 else f"system{i + 1}", "Them", m) for i, m in enumerate(dev.get("monitors") or [dev["monitor"]])] if them else []
            if me:
                sources.append(("mic", "Me", dev["mic"]))
            for name, speaker, src in sources:
                li = Listener(src, speaker, stt, self.buffer, self._popen, self._segmenter(), denoise=(name == "mic"))
                li.start()
                self._ls[name] = li

    def stop(self) -> None:
        with self._lock:
            for li in self._ls.values():
                li.stop()
            self._ls = {}

    def state(self) -> dict:
        with self._lock:
            errs = [li.error for li in self._ls.values() if li.error]
            return {"listening": {k: li.alive() for k, li in self._ls.items()}, "error": errs[0] if errs else "",
                    "speaking": any(getattr(li.seg, "speaking", False) for li in self._ls.values()),
                    "vad": "silero" if any(type(getattr(li.seg, "vad", None)).__name__ == "SileroVad" for li in self._ls.values()) else "basic",
                    "total": self.buffer.total(), "level": round(max([li.level for li in self._ls.values()] or [0.0]), 3),
                    "heardAgo": round(time.time() - max([li.heard for li in self._ls.values()] or [0.0]), 1) if any(li.heard for li in self._ls.values()) else None}


class Dictation:
    """Record the mic until stop() (or 45 s), transcribe once, hand back the text."""

    def __init__(self, make_stt_fn, devices_fn, popen=subprocess.Popen):
        self._make_stt, self._devices, self._popen = make_stt_fn, devices_fn, popen
        self._lock, self._job, self._next = threading.Lock(), None, 1

    def start(self) -> int:
        stt, mic = self._make_stt(), self._devices()["mic"]
        with self._lock:
            if self._job and self._job["status"] in ("recording", "transcribing"):
                raise AiError("bad", "Already dictating")
            jid, self._next = self._next, self._next + 1
            self._job = {"id": jid, "status": "recording", "text": "", "error": "", "stop": threading.Event()}
            job = self._job
        threading.Thread(target=self._run, args=(job, stt, mic), daemon=True, name="dictation").start()
        return jid

    def _run(self, job, stt, mic):
        try:
            p = self._popen(capture_cmd(mic, denoise=True), stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL)
        except OSError:
            job["error"], job["status"] = "ffmpeg is not available", "failed"
            return
        pcm, end = [], time.monotonic() + 45
        try:
            while not job["stop"].is_set() and time.monotonic() < end:
                chunk = p.stdout.read(4096)
                if not chunk:
                    break
                pcm.append(chunk)
        finally:
            p.terminate()
        data = b"".join(pcm)
        job["status"] = "transcribing"
        if len(data) < RATE or rms(data) < 0.004:
            job["error"], job["status"] = "I didn't hear anything", "failed"
            return
        try:
            job["text"], job["status"] = stt.transcribe(wav_bytes(data)), "done"
        except AiError as e:
            job["error"], job["status"] = str(e), "failed"

    def poll(self, jid: int) -> dict:
        j = self._job
        if not j or j["id"] != jid:
            raise AiError("bad", "No such dictation")
        return {"status": j["status"], "text": j["text"], "error": j["error"]}

    def stop(self, jid: int) -> None:
        if self._job and self._job["id"] == jid:
            self._job["stop"].set()
