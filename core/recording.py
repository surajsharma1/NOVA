"""Screen-recording support that needs no GUI: audio capture via ffmpeg, muxing, DB records.
The Qt video capture itself lives in recorder_qt.py. Never deletes any file."""
import os
import re
import subprocess
import threading
import time
from pathlib import Path
from core.deps import resolve

AUDIO_MODES = ("none", "mic", "system", "both")
CAPTURE_MODES = ("screen", "window")


class RecordingError(ValueError):
    """Message is safe to show to the user."""


DEFAULT_RECORDINGS = Path.home() / "Videos" / "Meeting"
_chosen_dir: Path | None = None      # the folder picked in Settings; None = the default


def default_recordings_dir() -> Path:
    return Path(os.environ.get("NOVA_MEETINGS_DIR") or DEFAULT_RECORDINGS)


def set_recordings_dir(path) -> Path | None:
    """Choose where recordings and meeting notes are saved (None or "" = back to the default). The folder is created if it is
    missing and must be writable; raises RecordingError (safe to show) otherwise."""
    global _chosen_dir
    if not path:
        _chosen_dir = None
        return None
    if not isinstance(path, str) or "\0" in path:
        raise RecordingError("That folder isn't valid")
    folder = Path(os.path.expanduser(path))
    if not folder.is_absolute():
        raise RecordingError("Choose a full folder path, for example /home/you/Videos")
    try:
        folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    except OSError as e:
        raise RecordingError(f"Can't use that folder: {e.strerror or e}")
    if not os.access(folder, os.W_OK | os.X_OK):
        raise RecordingError("NOVA can't write to that folder")
    _chosen_dir = folder
    return folder


def recordings_dir() -> Path:
    """Where recordings and meeting notes land automatically: the folder chosen in Settings, else ~/Videos/Meeting."""
    d = _chosen_dir or default_recordings_dir()
    d.mkdir(parents=True, exist_ok=True, mode=0o700)
    return d


SCREEN_TOKEN = re.compile(r"[A-Za-z0-9_.\-]{1,200}")


class ScreenMemory:
    """The screen you picked, remembered as the desktop's restore token so the next recording needs no picker. The token
    only works for NOVA's own session with the desktop's screen-sharing service and is kept private to you."""

    def __init__(self, path):
        self._path = Path(path)

    def get(self) -> str:
        try:
            token = self._path.read_text().strip()
        except OSError:
            return ""
        return token if SCREEN_TOKEN.fullmatch(token) else ""

    def set(self, token) -> None:
        if isinstance(token, str) and SCREEN_TOKEN.fullmatch(token):
            self._path.parent.mkdir(parents=True, exist_ok=True)
            fd = os.open(self._path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
            os.fchmod(fd, 0o600)                 # private even when the file already existed with looser permissions
            with os.fdopen(fd, "w") as f:
                f.write(token)

    def clear(self) -> None:
        self._path.unlink(missing_ok=True)


def slug(title: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:40] or "recording"


def safe_name(title: str, limit: int = 80) -> str:
    """Readable file name: keeps spaces/unicode, drops path separators and control characters."""
    name = re.sub(r'[\\/:*?"<>|\x00-\x1f]+', " ", title or "")
    name = re.sub(r"\s+", " ", name).strip(" .")[:limit].strip(" .")
    return name or "Meeting"


def unique_stem(title: str, date: str, base: Path | None = None) -> str:
    """'<Title> <date>' (+ ' (2)', ' (3)'... if a file of that name already exists)."""
    base = base or recordings_dir()
    stem, n = f"{safe_name(title)} {date}", 1
    while any((base / f"{stem}{'' if n == 1 else f' ({n})'}{ext}").exists() for ext in (".webm", ".mp4", ".md")):
        n += 1
    return stem if n == 1 else f"{stem} ({n})"


def new_paths(rec_id: int, title: str, base: Path | None = None, stem: str = "") -> dict:
    """Final file plus the raw parts (kept on disk; NOVA never deletes files)."""
    base = base or recordings_dir()
    stem = stem or unique_stem(title, time.strftime("%Y-%m-%d"), base)
    final = base / f"{stem}.webm"
    if final.exists():  # a second recording in the same meeting
        stem = f"{stem} #{rec_id}"
        final = base / f"{stem}.webm"
    parts = base / ".parts" / f"{stem} [{rec_id}]"
    parts.mkdir(parents=True, exist_ok=True, mode=0o700)
    return {"final": str(final), "video": str(parts / "video.webm"), "audio": str(parts / "audio.mka")}


def audio_cmd(mode: str, out: str, mic: str = "default", monitor: str = "default") -> list:
    """ffmpeg argv recording mic and/or system sound (PipeWire via its pulse layer)."""
    if mode not in ("mic", "system", "both"):
        raise RecordingError("No audio source selected")
    inputs = {"mic": [mic], "system": [monitor], "both": [mic, monitor]}[mode]
    cmd = [resolve("ffmpeg"), "-hide_banner", "-loglevel", "error", "-y"]
    for src in inputs:
        cmd += ["-f", "pulse", "-i", src]
    if mode == "both":
        cmd += ["-filter_complex", "amix=inputs=2:duration=longest:normalize=0"]
    return cmd + ["-c:a", "libopus", "-b:a", "96k", out]


def mux_cmd(video: str, audio: str | None, out: str) -> list:
    base = [resolve("ffmpeg"), "-hide_banner", "-loglevel", "error", "-y", "-i", video]
    if audio and out.endswith(".webm"):    # VP8 + Opus are both valid in WebM: no re-encoding at all
        return base + ["-i", audio, "-map", "0:v:0", "-map", "1:a:0", "-c", "copy", out]
    if audio:
        return base + ["-i", audio, "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy", "-c:a", "aac", "-b:a", "128k", out]
    return base + ["-c", "copy", out]


def discover_audio(run=subprocess.run) -> dict:
    """Default mic source and the monitor of the default output (= system sound)."""
    def pactl(*args):
        try:
            r = run(["pactl", *args], capture_output=True, text=True, timeout=3)
            return r.stdout.strip() if r.returncode == 0 else ""
        except (OSError, subprocess.TimeoutExpired):
            return ""
    source, sink = pactl("get-default-source"), pactl("get-default-sink")
    monitor = f"{sink}.monitor" if sink else "default"
    # every output that is playing right now, so a call on another speaker/headset/HDMI is heard too (default first, max 3)
    monitors = [monitor]
    for line in pactl("list", "short", "sources").splitlines():
        cols = line.split("\t")
        if len(cols) >= 5 and cols[1].endswith(".monitor") and cols[4].strip() == "RUNNING" and cols[1] not in monitors:
            monitors.append(cols[1])
    return {"mic": source or "default", "monitor": monitor, "monitors": monitors[:3], "available": bool(source or sink)}


class AudioCapture:
    """Runs one ffmpeg process; stops it gracefully so the file is finalized."""

    def __init__(self, popen=subprocess.Popen):
        self._popen, self._proc = popen, None

    def start(self, mode, out, mic, monitor):
        try:
            self._proc = self._popen(audio_cmd(mode, out, mic, monitor), stdin=subprocess.PIPE,
                                     stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, start_new_session=True)
        except FileNotFoundError:
            raise RecordingError("ffmpeg is not installed (needed for audio)")

    def alive(self) -> bool:
        return self._proc is not None and self._proc.poll() is None

    def stop(self) -> str:
        """Returns ffmpeg's stderr (empty on success)."""
        p, self._proc = self._proc, None
        if not p:
            return ""
        try:
            p.stdin.write(b"q")
            p.stdin.flush()
        except (OSError, ValueError):
            pass
        try:
            _, err = p.communicate(timeout=8)
        except subprocess.TimeoutExpired:
            p.terminate()
            _, err = p.communicate(timeout=3)
        return (err or b"").decode(errors="replace").strip()[-300:]


def mux(video: str, audio: str | None, out: str, run=subprocess.run) -> None:
    if audio and not (os.path.isfile(audio) and os.path.getsize(audio) > 0):
        audio = None  # audio capture failed; keep the video rather than lose it
    try:
        r = run(mux_cmd(video, audio, out), capture_output=True, text=True, timeout=600)
    except FileNotFoundError:
        raise RecordingError("ffmpeg is not installed (needed to finish the recording)")
    if r.returncode != 0:
        raise RecordingError(f"Could not finalize recording: {(r.stderr or '').strip()[-200:]}")


class RecordingStore:
    def __init__(self, db):
        self._db = db

    def create(self, title, mode, audio, session_id=None) -> int:
        if mode not in CAPTURE_MODES:
            raise RecordingError("Capture mode must be 'screen' or 'window'")
        if audio not in AUDIO_MODES:
            raise RecordingError("Invalid audio option")
        return self._db.execute(
            "INSERT INTO recordings(session_id, title, mode, audio, started_wall) VALUES (?,?,?,?,?)",
            (session_id, title[:200], mode, audio, time.time()))

    def update(self, rec_id: int, **fields) -> None:
        allowed = {"path", "started_wall", "duration_s", "size_bytes", "status", "error"}
        keys = [k for k in fields if k in allowed]
        if keys:
            self._db.execute(f"UPDATE recordings SET {', '.join(k + '=?' for k in keys)} WHERE id=?",
                             [fields[k] for k in keys] + [rec_id])

    def get(self, rec_id: int):
        r = self._db.query_one("SELECT * FROM recordings WHERE id=?", (rec_id,))
        return self._out(r) if r else None

    def list(self, session_id=None) -> list:
        q, args = "SELECT * FROM recordings", ()
        if session_id is not None:
            q, args = q + " WHERE session_id=?", (session_id,)
        return [self._out(r) for r in self._db.query(q + " ORDER BY id DESC", args)]

    def forget(self, rec_id: int) -> None:
        """Removes only the list entry; the video file stays on disk."""
        self._db.execute("DELETE FROM recordings WHERE id=?", (rec_id,))

    def fail_interrupted(self) -> None:
        self._db.execute("UPDATE recordings SET status='failed', error='NOVA closed during recording' "
                         "WHERE status IN ('starting','recording','finishing')")

    @staticmethod
    def _out(r: dict) -> dict:
        return {"id": r["id"], "sessionId": r["session_id"], "title": r["title"], "mode": r["mode"],
                "audio": r["audio"], "path": r["path"], "startedWall": r["started_wall"],
                "duration": r["duration_s"], "size": r["size_bytes"], "status": r["status"], "error": r["error"]}


class NullRecorder:
    """Used when Qt capture is unavailable (tests, headless)."""

    def state(self) -> dict:
        return {"status": "idle", "recordingId": None, "message": ""}

    def start(self, opts: dict) -> dict:
        raise RecordingError("Screen recording is not available in this environment")

    def remembered(self) -> bool:
        return False

    def forget_screen(self) -> None:
        pass

    def stop(self) -> None:
        pass
