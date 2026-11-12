import pytest

from core.autostart import autostart_file, is_enabled, set_enabled
from core.db import Database
from core.meeting import AudioRecorder, MeetingError, MeetingService


class Clock:
    def __init__(self): self.t = 1_000_000.0
    def __call__(self): return self.t


@pytest.fixture
def m():
    clock = Clock()
    return MeetingService(Database(":memory:"), clock), clock


def test_timer_pause_resume_excludes_paused_time(m):
    svc, clock = m
    svc.start("Planning")
    clock.t += 30
    assert svc.state()["elapsed"] == 30
    svc.pause()
    clock.t += 100
    assert svc.state()["elapsed"] == 30 and svc.state()["state"] == "paused"
    svc.resume()
    clock.t += 15
    assert svc.stop()["duration"] == 45


def test_notes_are_timestamped_by_offset(m):
    svc, clock = m
    svc.start("x")
    clock.t += 5
    svc.add_note("first")
    clock.t += 20
    svc.pause()
    clock.t += 500
    svc.add_note("while paused")
    sid = svc.stop()["sessionId"]
    notes = svc.session(sid)["notes"]
    assert [(n["offset"], n["text"]) for n in notes] == [(5, "first"), (25, "while paused")]


def test_saved_sessions_listed_newest_first(m):
    svc, clock = m
    for t in ("a", "b"):
        svc.start(t)
        svc.add_note("n")
        clock.t += 60
        svc.stop()
    s = svc.sessions()
    assert [x["title"] for x in s] == ["b", "a"] and s[0]["duration"] == 60 and s[0]["noteCount"] == 1
    svc.delete_session(s[0]["id"])
    assert len(svc.sessions()) == 1


def test_guards(m):
    svc, _ = m
    for fn in (svc.pause, svc.resume, svc.stop):
        with pytest.raises(MeetingError):
            fn()
    svc.start("x")
    with pytest.raises(MeetingError, match="already"):
        svc.start("y")
    with pytest.raises(MeetingError, match="empty"):
        svc.add_note("   ")
    with pytest.raises(MeetingError, match="Stop the meeting"):
        svc.delete_session(svc.state()["sessionId"])


def test_crash_recovery_closes_open_sessions():
    db = Database(":memory:")
    clock = Clock()
    a = MeetingService(db, clock)
    a.start("crashed")
    clock.t += 42
    a.add_note("last words")
    b = MeetingService(db, clock)  # simulates restart
    s = b.sessions()
    assert len(s) == 1 and s[0]["duration"] == 42 and b.state()["state"] == "idle"


def test_audio_stub_is_clearly_unimplemented():
    with pytest.raises(NotImplementedError):
        AudioRecorder().start(1)


# ---- autostart
def test_autostart_writes_and_removes_only_its_file(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    other = tmp_path / "autostart" / "other.desktop"
    other.parent.mkdir(parents=True)
    other.write_text("keep me")
    set_enabled(True, "/home/me/My work/NOVA/start.sh")
    text = autostart_file().read_text()
    assert 'Exec="/home/me/My work/NOVA/start.sh" --tray' in text and is_enabled()
    set_enabled(False, "x")
    set_enabled(False, "x")  # idempotent
    assert not is_enabled() and other.read_text() == "keep me"
