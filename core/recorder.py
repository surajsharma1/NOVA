"""Screen/window recording supervisor. The capture itself runs in capture/nova_capture.py (system python:
GStreamer + PipeWire, KDE's picker for a screen OR a window), so a capture problem cannot freeze NOVA.
Audio is recorded separately with ffmpeg and muxed in when you stop. Never deletes any file."""
import json
import subprocess
import threading
import time
from pathlib import Path

from core import recording as R
from core.deps import system_python

HELPER = Path(__file__).resolve().parent.parent / "capture" / "nova_capture.py"
ACTIVE = ("starting", "recording", "finishing")


class Recorder:
    def __init__(self, store: R.RecordingStore, popen=subprocess.Popen, helper=HELPER, python=None,
                 audio_factory=R.AudioCapture, discover=R.discover_audio, mux=R.mux, clock=time.time, memory=None):
        """`memory`: a ScreenMemory that lets "remember my screen" skip the picker; None switches that feature off."""
        self._memory = memory
        self._store, self._popen, self._helper, self._python = store, popen, str(helper), python or system_python()
        self._audio_factory, self._discover, self._mux, self._clock = audio_factory, discover, mux, clock
        self._lock = threading.Lock()
        self._state = {"status": "idle", "recordingId": None, "message": ""}
        self._proc = None
        self._thread = None
        store.fail_interrupted()

    # ---- thread-safe API (called from bridge workers)
    def state(self) -> dict:
        with self._lock:
            return dict(self._state)

    def start(self, opts: dict) -> dict:
        mode, audio = opts.get("mode", "screen"), opts.get("audio", "none")
        title = str(opts.get("title") or "Recording")
        with self._lock:
            if self._state["status"] in ACTIVE:
                raise R.RecordingError("A recording is already in progress")
            rec_id = self._store.create(title, mode, audio, opts.get("sessionId"))  # validates mode/audio
            self._state = {"status": "starting", "recordingId": rec_id, "message": "Waiting for the screen picker…"}
        o = {**opts, "id": rec_id, "title": title, "audio": audio}
        self._thread = threading.Thread(target=self._run, args=(o,), daemon=True, name="recorder")
        self._thread.start()
        return {"recordingId": rec_id}

    def remembered(self) -> bool:
        return bool(self._memory and self._memory.get())

    def forget_screen(self) -> None:
        if self._memory:
            self._memory.clear()

    def stop(self) -> None:
        proc = self._proc
        if proc and proc.poll() is None:
            self._send(proc, {"cmd": "stop"})

    def shutdown(self, wait: float = 12.0) -> None:
        """Finish cleanly when NOVA quits (the file gets its duration and the audio is muxed)."""
        self.stop()
        if self._thread:
            self._thread.join(wait)

    # ---- internals
    def _set(self, status, message="", **extra):
        with self._lock:
            self._state = {**self._state, "status": status, "message": message, **extra}

    @staticmethod
    def _send(proc, msg: dict) -> None:
        try:
            proc.stdin.write(json.dumps(msg) + "\n")
            proc.stdin.flush()
        except (OSError, ValueError):
            pass

    def _fail(self, rec_id: int, message: str, audio=None):
        if audio:
            audio.stop()
        self._store.update(rec_id, status="failed", error=message)
        self._set("failed", message)

    def _run(self, o: dict):
        rec_id, audio = o["id"], None
        try:
            paths = R.new_paths(rec_id, o["title"], stem=o.get("stem", ""))
            self._store.update(rec_id, path=paths["final"])
            self._proc = proc = self._popen([self._python, self._helper], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                            stderr=subprocess.DEVNULL, text=True, start_new_session=True)
        except (OSError, R.RecordingError) as e:
            return self._fail(rec_id, f"Could not start the capture helper: {e}")
        remember = bool(o.get("remember")) and self._memory is not None
        start = {"cmd": "start", "out": paths["video"], "fps": 30}
        if remember:
            start.update(remember=True, token=self._memory.get())
        self._send(proc, start)
        started, finished, error = None, False, ""
        for line in proc.stdout:
            try:
                ev = json.loads(line)
            except ValueError:
                continue
            kind = ev.get("event")
            if kind == "portal":
                self._set("starting", ev.get("message", ""))
            elif kind == "screen_token" and remember:
                self._memory.set(ev.get("token"))
            elif kind == "recording":
                warn = ""
                try:  # start audio at the same instant the video starts, so they stay in sync
                    if o["audio"] != "none":
                        dev = self._discover()
                        audio = self._audio_factory()
                        audio.start(o["audio"], paths["audio"], dev["mic"], dev["monitor"])
                except R.RecordingError as e:
                    audio, warn = None, f"Recording without audio: {e}"
                started = self._clock()
                self._store.update(rec_id, started_wall=started, status="recording")
                self._set("recording", warn)
            elif kind == "finished":
                finished = True
                break
            elif kind == "error":
                error = ev.get("message", "Capture failed")
                break
        self._proc = None
        try:
            proc.stdin.close()
        except OSError:
            pass
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
        if error or not finished:
            return self._fail(rec_id, error or "Screen capture ended unexpectedly", audio)
        self._set("finishing", "Finishing recording…")
        try:
            err = audio.stop() if audio else ""
            self._mux(paths["video"], paths["audio"] if audio else None, paths["final"])
            size = Path(paths["final"]).stat().st_size
            self._store.update(rec_id, status="ready", duration_s=int(self._clock() - (started or self._clock())),
                               size_bytes=size, error=f"Audio problem: {err}" if err else "")
            self._set("idle")
        except (OSError, R.RecordingError) as e:
            self._fail(rec_id, str(e))
