import io
import json
import os
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace as R_

import pytest

from core import recording as R
from core.db import Database
from core.recorder import Recorder
from core.recording import RecordingError, RecordingStore


class FakeHelper:
    """Stands in for capture/nova_capture.py: replays events and records the commands it receives."""

    def __init__(self, events, hold=False):
        self.cmds, self.events, self.hold, self.gate = [], events, hold, threading.Event()
        self.stdin = R_(write=lambda s: self.cmds.append(json.loads(s)), flush=lambda: None, close=lambda: None)
        self.stdout = self._gen()
        self.killed = False

    def _gen(self):
        for e in self.events:
            if e == "WAIT_FOR_STOP":
                self.gate.wait(5)
                continue
            yield json.dumps(e) + "\n"

    def poll(self): return None if not self.gate.is_set() and self.hold else 0
    def wait(self, timeout=None): return 0
    def kill(self): self.killed = True


class FakeAudio:
    def __init__(self): self.started, self.stopped = None, False
    def start(self, mode, out, mic, monitor): self.started = (mode, out, mic, monitor)
    def stop(self): self.stopped = True; return ""


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("NOVA_MEETINGS_DIR", str(tmp_path))
    db = Database(":memory:")
    return RecordingStore(db), tmp_path


def make(store, helper, audio=None, mux=None, clock=None, **kw):
    mux_calls = []
    rec = Recorder(store, popen=lambda *a, **k: helper, helper="/x/nova_capture.py", python="/usr/bin/python3",
                   audio_factory=lambda: audio or FakeAudio(), discover=lambda: {"mic": "MIC", "monitor": "SINK.monitor"},
                   mux=mux or (lambda v, a, o: (mux_calls.append((v, a, o)), Path(o).write_bytes(b"webm-data"))[1]),
                   clock=clock or time.time, **kw)
    rec.mux_calls = mux_calls
    return rec


def wait_state(rec, status, timeout=3):
    end = time.time() + timeout
    while time.time() < end:
        if rec.state()["status"] == status:
            return True
        time.sleep(0.01)
    return False


def test_full_flow_with_audio_muxes_and_marks_ready(env):
    store, tmp = env
    h = FakeHelper([{"event": "portal", "message": "pick"}, {"event": "recording", "size": "1920x1080"}, "WAIT_FOR_STOP",
                    {"event": "finished", "path": "x", "bytes": 5}], hold=True)
    audio = FakeAudio()
    rec = make(store, h, audio=audio)
    rid = rec.start({"mode": "screen", "audio": "both", "title": "Standup", "stem": "Standup 2026-10-21"})["recordingId"]
    assert wait_state(rec, "recording")
    assert audio.started[0] == "both" and audio.started[2:] == ("MIC", "SINK.monitor")           # audio starts with the video
    assert h.cmds[0]["cmd"] == "start" and h.cmds[0]["out"].endswith("video.webm") and h.cmds[0]["fps"] == 30
    assert store.get(rid)["status"] == "recording"
    rec.stop()
    assert h.cmds[-1] == {"cmd": "stop"}
    h.gate.set()
    assert wait_state(rec, "idle")
    row = store.get(rid)
    assert row["status"] == "ready" and row["path"] == str(tmp / "Standup 2026-10-21.webm") and row["size"] == 9
    video, aud, final = rec.mux_calls[0]
    assert video.endswith("video.webm") and aud.endswith("audio.mka") and final == row["path"] and audio.stopped


def test_no_audio_means_no_audio_capture_and_plain_remux(env):
    store, _ = env
    h = FakeHelper([{"event": "recording", "size": "1x1"}, {"event": "finished", "path": "x", "bytes": 1}])
    audio = FakeAudio()
    rec = make(store, h, audio=audio)
    rec.start({"mode": "screen", "audio": "none", "title": "T"})
    assert wait_state(rec, "idle") and audio.started is None and rec.mux_calls[0][1] is None


def test_helper_error_event_is_reported_and_audio_cleaned_up(env):
    store, _ = env
    audio = FakeAudio()
    h = FakeHelper([{"event": "recording", "size": "1x1"}, {"event": "error", "message": "Capture error: boom"}])
    rec = make(store, h, audio=audio)
    rid = rec.start({"mode": "screen", "audio": "mic", "title": "T"})["recordingId"]
    assert wait_state(rec, "failed")
    assert rec.state()["message"] == "Capture error: boom" and audio.stopped and store.get(rid)["status"] == "failed"
    assert store.get(rid)["error"] == "Capture error: boom"


def test_user_cancelling_the_picker_is_a_clean_failure(env):
    store, _ = env
    rec = make(store, FakeHelper([{"event": "portal", "message": "x"}, {"event": "error", "message": "Screen sharing was cancelled"}]))
    rec.start({"mode": "screen", "audio": "none", "title": "T"})
    assert wait_state(rec, "failed") and "cancelled" in rec.state()["message"]
    rec.start({"mode": "screen", "audio": "none", "title": "again"})      # a failed state never blocks the next attempt


def test_helper_dying_silently_is_detected(env):
    store, _ = env
    rec = make(store, FakeHelper([{"event": "recording", "size": "1x1"}]))
    rec.start({"mode": "screen", "audio": "none", "title": "T"})
    assert wait_state(rec, "failed") and "ended unexpectedly" in rec.state()["message"]


def test_audio_failure_keeps_the_video(env):
    store, _ = env

    class NoFfmpeg(FakeAudio):
        def start(self, *a): raise RecordingError("ffmpeg is not installed (needed for audio)")
    h = FakeHelper([{"event": "recording", "size": "1x1"}, {"event": "finished", "path": "x", "bytes": 1}])
    rec = make(store, h, audio=NoFfmpeg())
    rid = rec.start({"mode": "screen", "audio": "mic", "title": "T"})["recordingId"]
    assert wait_state(rec, "idle") and store.get(rid)["status"] == "ready" and rec.mux_calls[0][1] is None


def test_one_recording_at_a_time_and_bad_options_rejected(env):
    store, _ = env
    h = FakeHelper([{"event": "recording", "size": "1x1"}, "WAIT_FOR_STOP", {"event": "finished", "path": "x", "bytes": 1}], hold=True)
    rec = make(store, h)
    rec.start({"mode": "screen", "audio": "none", "title": "T"})
    assert wait_state(rec, "recording")
    with pytest.raises(RecordingError, match="already"):
        rec.start({"mode": "screen", "audio": "none", "title": "again"})
    h.gate.set()
    assert wait_state(rec, "idle")
    for bad in ({"mode": "webcam", "audio": "none"}, {"mode": "screen", "audio": "loud"}):
        with pytest.raises(RecordingError):
            rec.start(bad)


def test_mux_failure_is_reported(env):
    store, _ = env

    def bad_mux(v, a, o):
        raise RecordingError("Could not finalize recording: boom")
    rec = make(store, FakeHelper([{"event": "recording", "size": "1x1"}, {"event": "finished", "path": "x", "bytes": 1}]), mux=bad_mux)
    rid = rec.start({"mode": "screen", "audio": "none", "title": "T"})["recordingId"]
    assert wait_state(rec, "failed") and "finalize" in store.get(rid)["error"]


def test_missing_helper_process_is_reported(env):
    store, _ = env
    rec = Recorder(store, popen=lambda *a, **k: (_ for _ in ()).throw(FileNotFoundError("nope")), helper="/x", python="/p",
                   discover=lambda: {}, mux=lambda *a: None)
    rec.start({"mode": "screen", "audio": "none", "title": "T"})
    assert wait_state(rec, "failed") and "capture helper" in rec.state()["message"]


def test_shutdown_finishes_an_active_recording(env):
    store, _ = env
    h = FakeHelper([{"event": "recording", "size": "1x1"}, "WAIT_FOR_STOP", {"event": "finished", "path": "x", "bytes": 1}], hold=True)
    rec = make(store, h)
    rid = rec.start({"mode": "screen", "audio": "none", "title": "T"})["recordingId"]
    assert wait_state(rec, "recording")
    threading.Timer(0.2, h.gate.set).start()
    rec.shutdown(wait=3)
    assert h.cmds[-1] == {"cmd": "stop"} and store.get(rid)["status"] == "ready"


# ---- the real helper, end to end, without touching the desktop (needs system python with GStreamer)
HELPER = Path(__file__).resolve().parent.parent / "capture" / "nova_capture.py"
SYS_PY = "/usr/bin/python3"
have_gst = os.access(SYS_PY, os.X_OK) and subprocess.run(
    [SYS_PY, "-c", "import gi; gi.require_version('Gst','1.0'); from gi.repository import Gst; Gst.init(None); "
                   "assert Gst.ElementFactory.find('vp8enc') and Gst.ElementFactory.find('webmmux')"],
    capture_output=True).returncode == 0
needs_gst = pytest.mark.skipif(not have_gst or not shutil.which("ffprobe"), reason="system GStreamer/ffprobe not available")


@needs_gst
def test_real_helper_selftest_produces_a_valid_webm(tmp_path):
    out = tmp_path / "dir with spaces" / "t.webm"
    out.parent.mkdir()
    r = subprocess.run([SYS_PY, str(HELPER), "--selftest", "2", str(out)], capture_output=True, text=True, timeout=60, stdin=subprocess.DEVNULL)
    events = [json.loads(line) for line in r.stdout.splitlines()]
    assert [e["event"] for e in events] == ["recording", "finished"] and events[1]["bytes"] > 5000
    probe = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_name,width,height", "-of", "csv=p=0", str(out)],
                           capture_output=True, text=True).stdout.strip()
    assert probe == "vp8,1280,720"


@needs_gst
def test_helper_pipeline_text_is_safe_and_even_sized():
    code = ("import sys; sys.path.insert(0, %r); import nova_capture as n; "
            "print(n.pipeline_text('pipewiresrc fd=5 path=7', (1921, 1081), 30, 4))" % str(HELPER.parent))
    text = subprocess.run([SYS_PY, "-c", code], capture_output=True, text=True).stdout
    assert "width=1920,height=1080" in text and "location=" not in text and "name=sink" in text and "vp8enc" in text


@needs_gst
def test_helper_stops_cleanly_when_stdin_closes_and_ignores_garbage():
    p = subprocess.Popen([SYS_PY, str(HELPER)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    p.stdin.write("not json\n{\"cmd\": \"unknown\"}\n")
    p.stdin.close()
    p.wait(timeout=15)
    assert p.returncode == 0


def test_webm_mux_copies_streams_without_reencoding():
    c = R.mux_cmd("v.webm", "a.mka", "o.webm")
    assert c[c.index("-c") + 1] == "copy" and "aac" not in c and c[-1] == "o.webm"
    assert "aac" in R.mux_cmd("v.mp4", "a.mka", "o.mp4")           # the old mp4 path still re-encodes the audio


# ---- remembering the screen (no picker the second time)
def test_screen_memory_stores_only_valid_tokens_privately(tmp_path):
    mem = R.ScreenMemory(tmp_path / "data" / "screen_token")
    assert mem.get() == ""
    mem.set("abc-123_x.y")
    assert mem.get() == "abc-123_x.y" and (tmp_path / "data" / "screen_token").stat().st_mode & 0o777 == 0o600
    mem.set("bad token; rm -rf /")
    mem.set(None)
    assert mem.get() == "abc-123_x.y"                              # junk never replaces a good token
    (tmp_path / "data" / "screen_token").write_text("../../etc")
    assert mem.get() == ""                                         # a tampered file is ignored
    mem.clear(); mem.clear()
    assert mem.get() == ""


def test_remember_saves_the_token_and_the_next_recording_sends_it(env, tmp_path):
    store, _ = env
    mem = R.ScreenMemory(tmp_path / "tok")
    first = FakeHelper([{"event": "portal", "message": "pick"}, {"event": "screen_token", "token": "tok-1"},
                        {"event": "recording", "size": "1920x1080"}, "WAIT_FOR_STOP", {"event": "finished", "path": "x", "bytes": 1}])
    rec = make(store, first, memory=mem)
    assert not rec.remembered()
    rec.start({"mode": "screen", "audio": "none", "title": "A", "remember": True})
    wait_state(rec, "recording"); rec.stop(); wait_state(rec, "idle")
    assert first.cmds[0]["remember"] is True and first.cmds[0]["token"] == ""        # nothing remembered yet: the picker is shown
    assert mem.get() == "tok-1" and rec.remembered()
    second = FakeHelper([{"event": "recording", "size": "1920x1080"}, "WAIT_FOR_STOP", {"event": "finished", "path": "x", "bytes": 1}])
    rec2 = make(store, second, memory=mem)
    rec2.start({"mode": "screen", "audio": "none", "title": "B", "remember": True})
    wait_state(rec2, "recording"); rec2.stop(); wait_state(rec2, "idle")
    assert second.cmds[0]["token"] == "tok-1"
    rec2.forget_screen()
    assert not rec2.remembered()


def test_without_remember_nothing_is_sent_or_stored(env, tmp_path):
    store, _ = env
    mem = R.ScreenMemory(tmp_path / "tok")
    mem.set("old")
    helper = FakeHelper([{"event": "screen_token", "token": "new"}, {"event": "recording", "size": "1x1"}, "WAIT_FOR_STOP",
                         {"event": "finished", "path": "x", "bytes": 1}])
    rec = make(store, helper, memory=mem)
    rec.start({"mode": "screen", "audio": "none", "title": "C"})
    wait_state(rec, "recording"); rec.stop(); wait_state(rec, "idle")
    assert "remember" not in helper.cmds[0] and "token" not in helper.cmds[0] and mem.get() == "old"


def test_remember_is_ignored_when_the_feature_is_off(env):
    store, _ = env
    helper = FakeHelper([{"event": "recording", "size": "1x1"}, "WAIT_FOR_STOP", {"event": "finished", "path": "x", "bytes": 1}])
    rec = make(store, helper)                                      # no memory object
    rec.start({"mode": "screen", "audio": "none", "title": "D", "remember": True})
    wait_state(rec, "recording"); rec.stop(); wait_state(rec, "idle")
    assert "remember" not in helper.cmds[0] and not rec.remembered()


def test_screen_memory_tightens_permissions_and_never_writes_through_a_link(tmp_path):
    path = tmp_path / "tok"
    path.write_text("old"); path.chmod(0o644)
    mem = R.ScreenMemory(path)
    mem.set("new-token")
    assert path.stat().st_mode & 0o777 == 0o600 and mem.get() == "new-token"
    target = tmp_path / "victim"
    target.write_text("keep")
    link = tmp_path / "linked"
    link.symlink_to(target)
    with pytest.raises(OSError):
        R.ScreenMemory(link).set("tok")
    assert target.read_text() == "keep"
