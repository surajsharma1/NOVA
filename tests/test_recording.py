import os
import stat
import subprocess
from types import SimpleNamespace as R_

import pytest

from core import export, recording as rec
from core.api import build_dispatcher
from core.db import Database
from core.meeting import MeetingService
from core.recording import AudioCapture, RecordingError, RecordingStore, audio_cmd, mux, mux_cmd


# ---- ffmpeg commands
def test_audio_cmd_variants():
    mic = audio_cmd("mic", "a.mka", mic="alsa_input.x")
    assert mic[mic.index("-i") + 1] == "alsa_input.x" and "-filter_complex" not in mic and mic[-1] == "a.mka"
    sysc = audio_cmd("system", "a.mka", monitor="sink.monitor")
    assert "sink.monitor" in sysc and sysc.count("-i") == 1
    both = audio_cmd("both", "a.mka", mic="m", monitor="s.monitor")
    assert both.count("-i") == 2 and "amix=inputs=2:duration=longest:normalize=0" in both
    assert "shell" not in " ".join(both) and all(isinstance(a, str) for a in both)


@pytest.mark.parametrize("mode", ["none", "bogus", ""])
def test_audio_cmd_rejects_non_audio(mode):
    with pytest.raises(RecordingError):
        audio_cmd(mode, "x")


def test_mux_cmd_copies_video_and_encodes_audio():
    c = mux_cmd("v.mp4", "a.mka", "out.mp4")
    assert c[c.index("-c:v") + 1] == "copy" and "aac" in c and c[-1] == "out.mp4"
    assert "-i" in mux_cmd("v.mp4", None, "o.mp4") and "-map" not in mux_cmd("v.mp4", None, "o.mp4")


def test_mux_drops_missing_or_empty_audio_but_keeps_video(tmp_path):
    seen = []
    run = lambda cmd, **k: (seen.append(cmd), R_(returncode=0, stderr=""))[1]
    empty = tmp_path / "a.mka"
    empty.write_bytes(b"")
    mux("v.mp4", str(empty), "o.mp4", run=run)
    mux("v.mp4", str(tmp_path / "nope.mka"), "o.mp4", run=run)
    assert all("-map" not in c for c in seen)
    full = tmp_path / "b.mka"
    full.write_bytes(b"data")
    mux("v.mp4", str(full), "o.mp4", run=run)
    assert "-map" in seen[-1]


def test_mux_failure_and_missing_ffmpeg():
    with pytest.raises(RecordingError, match="Could not finalize"):
        mux("v", None, "o", run=lambda *a, **k: R_(returncode=1, stderr="boom"))

    def gone(*a, **k):
        raise FileNotFoundError()
    with pytest.raises(RecordingError, match="ffmpeg is not installed"):
        mux("v", None, "o", run=gone)


SOURCES = ("58\tspk.monitor\tPipeWire\ts32le 2ch 48000Hz\tSUSPENDED\n59\tmic_src\tPipeWire\ts32le 2ch 48000Hz\tSUSPENDED\n"
           "61\thdmi.monitor\tPipeWire\ts32le 2ch 48000Hz\tRUNNING\n62\tbt.monitor\tPipeWire\ts32le 2ch 48000Hz\tRUNNING\n")


def test_discover_audio():
    def run(cmd, **k):
        out = {"get-default-source": "mic_src\n", "get-default-sink": "spk\n", "list": SOURCES}[cmd[1]]
        return R_(returncode=0, stdout=out)
    d = rec.discover_audio(run)
    assert d["mic"] == "mic_src" and d["monitor"] == "spk.monitor" and d["available"] is True
    assert d["monitors"] == ["spk.monitor", "hdmi.monitor", "bt.monitor"]       # the default output plus every output playing now

    def broken(cmd, **k):
        raise FileNotFoundError()
    d = rec.discover_audio(broken)
    assert d["mic"] == "default" and d["available"] is False


# ---- AudioCapture lifecycle (fake process)
class FakeProc:
    def __init__(self, hang=False):
        self.stdin, self.hang, self.terminated = R_(write=lambda b: None, flush=lambda: None), hang, False

    def poll(self): return None
    def terminate(self): self.terminated = True

    def communicate(self, timeout=None):
        if self.hang and not self.terminated:
            raise subprocess.TimeoutExpired("ffmpeg", timeout)
        return b"", b"some warning"


def test_audio_capture_graceful_and_forced_stop():
    a = AudioCapture(popen=lambda *args, **k: FakeProc())
    a.start("mic", "o.mka", "m", "s")
    assert a.alive() and a.stop() == "some warning" and not a.alive() and a.stop() == ""
    p = FakeProc(hang=True)
    b = AudioCapture(popen=lambda *args, **k: p)
    b.start("mic", "o.mka", "m", "s")
    b.stop()
    assert p.terminated


def test_audio_capture_without_ffmpeg():
    def nope(*a, **k):
        raise FileNotFoundError()
    with pytest.raises(RecordingError, match="ffmpeg is not installed"):
        AudioCapture(popen=nope).start("mic", "o", "m", "s")


# ---- files + store
def test_new_paths_use_title_then_date_and_are_private(tmp_path):
    p = rec.new_paths(7, "Weekly Sync", base=tmp_path)
    import time as _t
    assert p["final"] == str(tmp_path / f"Weekly Sync {_t.strftime('%Y-%m-%d')}.webm")
    parts = os.path.dirname(p["video"])
    assert stat.S_IMODE(os.stat(parts).st_mode) == 0o700 and parts.startswith(str(tmp_path / ".parts"))
    assert rec.slug("###") == "recording"
    stem = rec.unique_stem("Weekly Sync", "2026-10-21", tmp_path)
    (tmp_path / f"{stem}.md").write_text("x")
    assert rec.unique_stem("Weekly Sync", "2026-10-21", tmp_path) == "Weekly Sync 2026-10-21 (2)"
    (tmp_path / "Weekly Sync 2026-10-21 (2).webm").write_bytes(b"x")
    assert rec.unique_stem("Weekly Sync", "2026-10-21", tmp_path) == "Weekly Sync 2026-10-21 (3)"


def test_second_recording_in_same_meeting_does_not_overwrite(tmp_path):
    a = rec.new_paths(1, "T", base=tmp_path, stem="T 2026-01-01")
    open(a["final"], "w").write("x")
    b = rec.new_paths(2, "T", base=tmp_path, stem="T 2026-01-01")
    assert a["final"] != b["final"] and b["final"].endswith("#2.webm")


def test_safe_name_blocks_path_tricks():
    assert rec.safe_name("../../etc/passwd") == "etc passwd"
    assert rec.safe_name("a/b\\c:d*e?f") == "a b c d e f"
    assert rec.safe_name("   ...  ") == "Meeting" and len(rec.safe_name("x" * 500)) <= 80
    assert "/" not in rec.safe_name("Q4 / Plan")


def test_store_lifecycle_and_forget_keeps_file(tmp_path):
    db = Database(":memory:")
    store = RecordingStore(db)
    video = tmp_path / "v.mp4"
    video.write_bytes(b"x")
    rid = store.create("t", "screen", "both")
    store.update(rid, path=str(video), status="ready", size_bytes=1, evil="DROP TABLE x")  # unknown field ignored
    assert store.get(rid)["status"] == "ready" and store.list()[0]["id"] == rid
    store.forget(rid)
    assert store.get(rid) is None and video.exists()
    for bad in (("webcam", "none"), ("screen", "loud")):
        with pytest.raises(RecordingError):
            store.create("t", *bad)


def test_interrupted_recordings_marked_failed():
    store = RecordingStore(Database(":memory:"))
    a, b = store.create("a", "screen", "none"), store.create("b", "screen", "none")
    store.update(b, status="ready")
    store.fail_interrupted()
    assert store.get(a)["status"] == "failed" and store.get(b)["status"] == "ready"


def test_recording_session_link_survives_session_delete():
    db = Database(":memory:")
    m = MeetingService(db)
    sid = m.start("x")["sessionId"]
    store = RecordingStore(db)
    rid = store.create("t", "screen", "none", sid)
    m.stop()
    m.delete_session(sid)
    assert store.get(rid)["sessionId"] is None


# ---- export
def test_meeting_export_has_video_positions_and_never_overwrites(tmp_path, monkeypatch):
    monkeypatch.setenv("NOVA_EXPORT_DIR", str(tmp_path / "exp"))
    session = {"id": 3, "title": "Plan / Q4", "startedAt": "2026-01-01T10:00:00+00:00", "duration": 3725,
               "notes": [{"id": 1, "offset": 65, "text": "decide", "wall": 1065.0}, {"id": 2, "offset": 70, "text": "x", "wall": None}]}
    recs = [{"path": "/v/a.mp4", "status": "ready", "startedWall": 1000.0}]
    text = export.meeting_markdown(session, recs)
    assert "# Plan / Q4" in text and "01:02:05" in text and "**00:01:05** _(video 00:01:05)_ decide" in text
    p1, p2 = export.export_meeting(session, recs), export.export_meeting(session, recs)
    assert p1 != p2 and os.path.isfile(p1) and os.path.isfile(p2)
    assert stat.S_IMODE(os.stat(p1).st_mode) == 0o600 and "/" not in os.path.basename(p1).replace(".md", "")


def test_notes_export(tmp_path, monkeypatch):
    monkeypatch.setenv("NOVA_EXPORT_DIR", str(tmp_path))
    path = export.export_notes([{"title": "A", "body": "text", "pinned": 1}, {"title": "", "body": "b", "pinned": 0}])
    out = open(path).read()
    assert "## A" in out and "## Untitled" in out


# ---- API wiring with a fake recorder
class FakeRecorder:
    def __init__(self): self.s, self.started = "idle", None
    def state(self): return {"status": self.s, "recordingId": 1, "message": ""}
    def start(self, o): self.started, self.s = o, "recording"; return {"recordingId": 1}
    def stop(self): self.s = "idle"


def test_api_recording_and_meeting_stop_ends_recording(tmp_path, monkeypatch):
    monkeypatch.setenv("NOVA_EXPORT_DIR", str(tmp_path))
    db, fake = Database(":memory:"), FakeRecorder()
    api = build_dispatcher(db, recorder=fake)
    sid = api.call("meeting.start", {"title": "Sync"})["data"]["sessionId"]
    r = api.call("recording.start", {"mode": "screen", "audio": "both", "title": "Sync", "sessionId": sid})
    assert r["ok"] and fake.started["audio"] == "both" and fake.started["sessionId"] == sid
    api.call("meeting.addNote", {"text": "hello"})
    assert api.call("meeting.stop", {})["ok"] and fake.s == "idle"        # stopping the meeting stops recording
    exp = api.call("export.meeting", {"id": sid})["data"]["path"]
    assert os.path.isfile(exp) and "hello" in open(exp).read()
    assert api.call("recording.open", {"id": 999})["ok"] is False        # unknown id: no path from the UI is trusted
    assert api.call("recording.open", {"id": "../../etc/passwd"})["ok"] is False


def test_api_without_recorder_reports_friendly_error():
    api = build_dispatcher(Database(":memory:"))
    r = api.call("recording.start", {"mode": "screen", "audio": "none"})
    assert r["ok"] is False and "not available" in r["error"]
    assert api.call("recording.state", {})["data"]["status"] == "idle"


# ---- the folder recordings are saved to
def test_recordings_folder_can_be_chosen_created_and_reset(tmp_path, monkeypatch):
    from core import recording as R
    monkeypatch.setattr(R, "_chosen_dir", None)
    monkeypatch.setattr(R, "DEFAULT_RECORDINGS", tmp_path / "default")
    monkeypatch.delenv("NOVA_MEETINGS_DIR", raising=False)
    assert R.recordings_dir() == tmp_path / "default"
    assert R.set_recordings_dir(str(tmp_path / "my" / "videos")) == tmp_path / "my" / "videos"
    assert R.recordings_dir() == tmp_path / "my" / "videos" and (tmp_path / "my" / "videos").is_dir()
    assert R.new_paths(1, "Interview")["final"].startswith(str(tmp_path / "my" / "videos"))      # new recordings use it
    assert R.set_recordings_dir("") is None and R.recordings_dir() == tmp_path / "default"


def test_unusable_recordings_folders_are_refused_in_plain_words(tmp_path, monkeypatch):
    from core import recording as R
    monkeypatch.setattr(R, "_chosen_dir", None)
    (tmp_path / "file").write_text("x")
    locked = tmp_path / "locked"
    locked.mkdir(mode=0o500)
    for bad in ("relative/folder", str(tmp_path / "file" / "inside"), "a\0b", 5, str(locked)):
        with pytest.raises(R.RecordingError):
            R.set_recordings_dir(bad)
    assert R._chosen_dir is None


def test_settings_api_saves_the_recordings_folder_and_falls_back_if_it_vanishes(tmp_path, monkeypatch):
    from core import recording as R
    from core.api import build_dispatcher
    from core.db import Database
    from core.secrets import SecretStore
    monkeypatch.setattr(R, "_chosen_dir", None)
    monkeypatch.setattr(R, "DEFAULT_RECORDINGS", tmp_path / "default")
    db = Database(":memory:")
    api = build_dispatcher(db, secrets=SecretStore())
    chosen = tmp_path / "chosen"
    r = api.call("settings.set", {"key": "recordings_dir", "value": str(chosen)})
    assert r["data"]["recordings_dir"] == str(chosen) and r["data"]["recordings_dir_custom"] and chosen.is_dir()
    bad = api.call("settings.set", {"key": "recordings_dir", "value": "nope/relative"})
    assert not bad["ok"] and "full folder path" in bad["error"] and api.call("settings.getAll", {})["data"]["recordings_dir"] == str(chosen)
    chosen.rmdir()
    db_settings_api = build_dispatcher(db, secrets=SecretStore())        # a restart with the saved folder gone: it is recreated
    assert db_settings_api.call("settings.getAll", {})["data"]["recordings_dir"] == str(chosen)
    assert api.call("settings.set", {"key": "recordings_dir", "value": ""})["data"]["recordings_dir_custom"] is False
