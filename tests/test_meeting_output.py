import os
import stat
from pathlib import Path

import pytest

from core.api import build_dispatcher
from core.db import Database
from core.meeting import MeetingError, MeetingService
from core.meeting_output import MeetingOutput, build_markdown
from core.notes import NoteStore
from core.recording import RecordingStore


class Clock:
    def __init__(self): self.t = 1_800_000_000.0
    def __call__(self): return self.t


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("NOVA_MEETINGS_DIR", str(tmp_path / "Meeting"))
    db, clock = Database(":memory:"), Clock()
    m = MeetingService(db, clock)
    notes, recs = NoteStore(db), RecordingStore(db)
    return db, clock, m, notes, recs, MeetingOutput(db, m, notes, recs), tmp_path


def test_files_named_title_then_date_and_note_titled_like_the_meeting(env):
    db, clock, m, notes, recs, out, tmp = env
    sid = m.start("Sprint Planning", agenda="1. Scope\n2. Risks", context="Q4 roadmap")["sessionId"]
    clock.t += 30; m.add_note("Ship beta on Friday")
    clock.t += 90; m.add_note("Risk: auth migration")
    m.stop()
    res = out.finish(sid)
    path = Path(res["exportPath"])
    date = __import__("datetime").datetime.fromtimestamp(1_800_000_000.0).strftime("%Y-%m-%d")
    assert path.parent == tmp / "Meeting" and path.name == f"Sprint Planning {date}.md"
    note = notes.get(res["noteId"])
    assert note["title"] == "Sprint Planning"                       # exactly the meeting header
    for needle in ("Ship beta on Friday", "Risk: auth migration", "00:00:30", "00:02:00", "1. Scope", "Q4 roadmap"):
        assert needle in note["body"] and needle in path.read_text()
    assert path.read_text().startswith("# Sprint Planning")
    assert stat.S_IMODE(os.stat(path).st_mode) == 0o600


def test_reexport_updates_same_note_and_file_without_duplicates(env):
    db, clock, m, notes, recs, out, tmp = env
    sid = m.start("Retro")["sessionId"]
    m.add_note("first"); m.stop()
    a = out.finish(sid)
    db.execute("INSERT INTO meeting_notes(session_id, offset_s, text) VALUES (?,?,?)", (sid, 99, "added later"))
    b = out.finish(sid)
    assert a == b and len(notes.list()) == 1 and "added later" in notes.get(a["noteId"])["body"]
    assert len(list((tmp / "Meeting").glob("*.md"))) == 1
    notes.delete(a["noteId"])                                         # user deleted the note: it is re-created, not crashed
    assert notes.get(out.finish(sid)["noteId"]) is not None


def test_same_title_same_day_gets_distinct_files(env):
    db, clock, m, notes, recs, out, tmp = env
    paths = []
    for _ in range(2):
        sid = m.start("Standup")["sessionId"]
        m.stop()
        paths.append(out.finish(sid)["exportPath"])
    assert paths[0] != paths[1] and paths[1].endswith("(2).md")


def test_recording_and_md_share_the_same_stem(env):
    db, clock, m, notes, recs, out, tmp = env
    sid = m.start("Client Call")["sessionId"]
    stem = m.session(sid)["fileStem"]
    from core.recording import new_paths
    assert Path(new_paths(1, "Client Call", stem=stem)["final"]).stem == stem
    m.stop()
    assert Path(out.finish(sid)["exportPath"]).stem == stem


def test_default_title_and_unicode_title(env):
    db, clock, m, notes, recs, out, tmp = env
    sid = m.start("")["sessionId"]
    assert m.session(sid)["title"] == "Meeting" and m.session(sid)["fileStem"].count("20") == 1   # date appears once
    m.stop()
    sid2 = m.start("Café ✨ / Q3: plan?")["sessionId"]
    m.stop()
    p = Path(out.finish(sid2)["exportPath"])
    assert p.parent == tmp / "Meeting" and "/" not in p.name and p.name.startswith("Café ✨ Q3 plan")


def test_ai_qa_and_transcript_sections_in_output(env):
    db, clock, m, notes, recs, out, tmp = env
    sid = m.start("Call")["sessionId"]
    db.execute("INSERT INTO meeting_ai(session_id, question, answer, created_at) VALUES (?,?,?,?)", (sid, "What now?", "Say X", 1.0))
    m.stop()
    body = notes.get(out.finish(sid)["noteId"])["body"]
    assert "## AI assistant" in body and "What now?" in body and "Say X" in body and "Transcript" not in body
    out2 = MeetingOutput(db, m, notes, recs, lambda: [{"speaker": "Them", "text": "hello", "t": "1"}])
    assert "**Them:** hello" in Path(out2.finish(sid, save_transcript=True)["exportPath"]).read_text()


def test_attachments_and_prep(env):
    db, clock, m, notes, recs, out, tmp = env
    n1, n2 = notes.create("Talking points", "A, B, C"), notes.create("Numbers", "42")
    sid = m.start("Review", agenda="Agenda!", context="ctx", note_ids=[n1, n2, n1])["sessionId"]
    prep = m.prep(sid)
    assert prep["agenda"] == "Agenda!" and [n["title"] for n in prep["notes"]] == ["Numbers", "Talking points"]
    m.detach(sid, n2)
    m.attach(sid, n2)
    m.set_prep(sid, agenda="New agenda")
    assert m.prep(sid)["agenda"] == "New agenda" and m.prep(sid)["context"] == "ctx"
    with pytest.raises(MeetingError):
        m.attach(sid, 9999)
    with pytest.raises(MeetingError):
        m.attach(sid, True)
    notes.delete(n1)                                                   # deleting a note just drops the attachment
    assert [n["id"] for n in m.prep(sid)["notes"]] == [n2]


def test_crash_recovery_writes_output_for_interrupted_meeting(tmp_path, monkeypatch):
    monkeypatch.setenv("NOVA_MEETINGS_DIR", str(tmp_path / "Meeting"))
    db, clock = Database(":memory:"), Clock()
    a = MeetingService(db, clock)
    a.start("Crashed call"); clock.t += 20; a.add_note("important point")
    api = build_dispatcher(db, meeting=MeetingService(db, clock))     # "restart"
    titles = [n["title"] for n in NoteStore(db).list()]
    assert titles == ["Crashed call"] and any((tmp_path / "Meeting").glob("Crashed call *.md"))
    assert api.call("meeting.state", {})["data"]["state"] == "idle"


def test_api_stop_returns_paths_and_start_accepts_prep(env):
    db, clock, m, notes, recs, out, tmp = env
    api = build_dispatcher(db, meeting=m)
    nid = api.call("notes.create", {"title": "Prep", "body": "my points"})["data"]["id"]
    r = api.call("meeting.start", {"title": "Board", "agenda": "a", "context": "c", "noteIds": [nid]})
    assert r["ok"] and api.call("meeting.prep", {"id": r["data"]["sessionId"]})["data"]["notes"][0]["body"] == "my points"
    api.call("meeting.addNote", {"text": "hello board"})
    stop = api.call("meeting.stop", {})["data"]
    assert Path(stop["exportPath"]).is_file() and stop["noteId"] and "outputError" not in stop
    assert api.call("meeting.start", {"title": "x", "noteIds": "nope"})["ok"] is False
    assert api.call("export.meeting", {"id": stop["sessionId"]})["data"]["path"] == stop["exportPath"]


def test_markdown_handles_empty_meeting():
    s = {"title": "T", "startedAt": "2026-01-01T10:00:00+00:00", "duration": 0, "agenda": "", "context": "", "notes": []}
    assert "_No notes were taken._" in build_markdown(s, [], [], [], True)


def test_video_positions_even_while_recording_is_still_finishing(env):
    db, clock, m, notes, recs, out, tmp = env
    sid = m.start("Demo")["sessionId"]
    rid = recs.create("Demo", "screen", "none", sid)
    clock.t += 10
    recs.update(rid, started_wall=clock.t, status="recording", path=str(tmp / "Demo.mp4"))
    clock.t += 5; m.add_note("shown at 5s into the video")
    recs.update(rid, status="finishing")
    m.stop()
    body = notes.get(out.finish(sid)["noteId"])["body"]
    assert "(video 00:00:05)" in body and "(finishing)" not in body and str(tmp / "Demo.mp4") in body
