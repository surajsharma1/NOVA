"""Automatic meeting output: a Notes entry titled like the meeting, plus a Markdown file next to the
recording in ~/Videos/Meeting - created when the meeting stops, so nothing depends on remembering to export."""
import os
import tempfile
from datetime import datetime
from pathlib import Path

from core.recording import recordings_dir


def _ts(s) -> str:
    s = int(s)
    return f"{s // 3600:02d}:{s % 3600 // 60:02d}:{s % 60:02d}"


def build_markdown(session: dict, recs: list, ai: list, transcript: list, with_title: bool, host: str = "") -> str:
    started = datetime.fromisoformat(session["startedAt"]).astimezone()
    out = [f"# {session['title']}", ""] if with_title else []
    out += [f"**Date:** {started:%A %d %B %Y, %H:%M} · **Duration:** {_ts(session['duration'])}" + (f" · **Host:** {host}" if host else ""), ""]
    for r in recs:
        if r["path"]:
            out.append(f"**Recording:** {r['path']}" + (" (failed)" if r["status"] == "failed" else ""))
    if recs:
        out.append("")
    if session["agenda"]:
        out += ["## Agenda", "", session["agenda"], ""]
    if session["context"]:
        out += ["## Context", "", session["context"], ""]
    ready = [r for r in recs if r["status"] in ("recording", "finishing", "ready") and r["startedWall"]]
    out += ["## Notes", ""]
    for n in session["notes"]:
        pos = f" _(video {_ts(max(n['wall'] - ready[0]['startedWall'], 0))})_" if ready and n.get("wall") else ""
        out.append(f"- **{_ts(n['offset'])}**{pos} {n['text']}")
    if not session["notes"]:
        out.append("_No notes were taken._")
    if ai:
        out += ["", "## AI assistant", ""]
        for q in ai:
            out += [f"**Q:** {q['question']}", "", q["answer"], ""]
    if transcript:
        out += ["", "## Transcript", ""] + [f"- **{t['speaker']}:** {t['text']}" for t in transcript]
    return "\n".join(out).rstrip() + "\n"


def _write_atomic(path: Path, text: str) -> None:
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".nova-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
        os.chmod(tmp, 0o600)
        os.replace(tmp, path)  # only ever replaces NOVA's own export for this meeting
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


class MeetingOutput:
    def __init__(self, db, meeting, notes, recordings, transcript_fn=lambda: [], host=lambda: ""):
        self._db, self._meeting, self._notes, self._recs = db, meeting, notes, recordings
        self._transcript_fn, self._host = transcript_fn, host

    def finish(self, sid: int, save_transcript: bool = False) -> dict:
        """Create or refresh the Notes entry and the .md file. Safe to call again (re-export)."""
        s = self._meeting.session(sid)
        recs = self._recs.list(sid)
        ai = self._db.query("SELECT question, answer FROM meeting_ai WHERE session_id=? ORDER BY id", (sid,))
        transcript = self._transcript_fn() if save_transcript else []
        note_body = build_markdown(s, recs, ai, transcript, with_title=False, host=self._host())

        note_id = s["noteId"]
        if note_id and self._notes.get(note_id):
            self._notes.update(note_id, s["title"], note_body)
        else:
            note_id = self._notes.create(s["title"], note_body)

        path = Path(s["exportPath"]) if s["exportPath"] else recordings_dir() / f"{s['fileStem'] or 'Meeting'}.md"
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        _write_atomic(path, build_markdown(s, recs, ai, transcript, with_title=True, host=self._host()))
        self._db.execute("UPDATE meeting_sessions SET note_id=?, export_path=? WHERE id=?", (note_id, str(path), sid))
        return {"noteId": note_id, "exportPath": str(path)}
