"""Meeting Mode: pausable timer, timestamped notes, saved sessions."""
import threading
import time
from datetime import datetime, timezone

from core.recording import unique_stem


class MeetingError(ValueError):
    pass


class AudioRecorder:
    """STUB — audio recording is intentionally NOT part of v1.
    Hook point: start()/stop() would be called from MeetingService.start/stop."""

    def start(self, session_id: int) -> None:
        raise NotImplementedError("Audio recording is not implemented in v1")

    def stop(self) -> None:
        raise NotImplementedError("Audio recording is not implemented in v1")


def _iso(ts: float) -> str:
    return datetime.fromtimestamp(ts, timezone.utc).isoformat(timespec="seconds")


class MeetingService:
    def __init__(self, db, clock=time.time):
        self._db, self._clock, self._lock = db, clock, threading.RLock()
        self._session = None  # {id, title, state, base, since}
        self._recover_interrupted()

    def _recover_interrupted(self):
        """Close sessions left open by a crash, using their last note's offset."""
        self.recovered = []
        for s in self._db.query("SELECT id, started_at FROM meeting_sessions WHERE ended_at IS NULL"):
            n = self._db.query_one("SELECT MAX(offset_s) AS m FROM meeting_notes WHERE session_id=?", (s["id"],))
            self._db.execute("UPDATE meeting_sessions SET ended_at=?, duration_s=? WHERE id=?",
                             (s["started_at"], n["m"] or 0, s["id"]))
            self.recovered.append(s["id"])  # the caller writes their notes/export

    def _elapsed(self) -> float:
        s = self._session
        return s["base"] + (self._clock() - s["since"] if s["state"] == "running" else 0)

    def state(self) -> dict:
        with self._lock:
            s = self._session
            if not s:
                return {"state": "idle", "sessionId": None, "title": "", "elapsed": 0}
            return {"state": s["state"], "sessionId": s["id"], "title": s["title"], "elapsed": self._elapsed()}

    def start(self, title: str = "", agenda: str = "", context: str = "", note_ids=()) -> dict:
        with self._lock:
            if self._session:
                raise MeetingError("A meeting is already in progress")
            title = (title or "").strip()[:200] or "Meeting"
            agenda, context = (agenda or "").strip()[:20000], (context or "").strip()[:20000]
            stem = unique_stem(title, datetime.fromtimestamp(self._clock()).strftime("%Y-%m-%d"))
            sid = self._db.execute(
                "INSERT INTO meeting_sessions(title, started_at, agenda, context, file_stem) VALUES (?,?,?,?,?)",
                (title, _iso(self._clock()), agenda, context, stem))
            for nid in dict.fromkeys(note_ids):
                self.attach(sid, nid)
            self._session = {"id": sid, "title": title, "state": "running", "base": 0.0, "since": self._clock()}
            return self.state()

    def pause(self) -> dict:
        with self._lock:
            s = self._require()
            if s["state"] == "running":
                s["base"], s["state"] = self._elapsed(), "paused"
            return self.state()

    def resume(self) -> dict:
        with self._lock:
            s = self._require()
            if s["state"] == "paused":
                s["state"], s["since"] = "running", self._clock()
            return self.state()

    def stop(self) -> dict:
        with self._lock:
            s = self._require()
            duration = int(self._elapsed())
            self._db.execute("UPDATE meeting_sessions SET ended_at=?, duration_s=? WHERE id=?",
                             (_iso(self._clock()), duration, s["id"]))
            self._session = None
            return {"sessionId": s["id"], "duration": duration}

    def add_note(self, text: str) -> dict:
        with self._lock:
            s = self._require()
            text = (text or "").strip()
            if not text:
                raise MeetingError("Note is empty")
            offset = int(self._elapsed())
            nid = self._db.execute("INSERT INTO meeting_notes(session_id, offset_s, text, created_at) VALUES (?,?,?,?)",
                                   (s["id"], offset, text[:5000], self._clock()))
            return {"id": nid, "offset": offset, "text": text[:5000]}

    # ---- prep material: agenda, context and the notes you chose to keep at hand
    def attach(self, sid: int, note_id) -> None:
        if isinstance(note_id, bool) or not isinstance(note_id, int) or not self._db.query_one(
                "SELECT id FROM notes WHERE id=?", (note_id,)):
            raise MeetingError("Note not found")
        self._db.execute("INSERT OR IGNORE INTO meeting_attachments(session_id, note_id) VALUES (?,?)", (sid, note_id))

    def detach(self, sid: int, note_id: int) -> None:
        self._db.execute("DELETE FROM meeting_attachments WHERE session_id=? AND note_id=?", (sid, note_id))

    def prep(self, sid: int) -> dict:
        s = self._db.query_one("SELECT agenda, context FROM meeting_sessions WHERE id=?", (sid,))
        if not s:
            raise MeetingError("Session not found")
        notes = self._db.query("SELECT n.id, n.title, n.body FROM meeting_attachments a JOIN notes n ON n.id=a.note_id "
                               "WHERE a.session_id=? ORDER BY n.title COLLATE NOCASE", (sid,))
        return {"agenda": s["agenda"], "context": s["context"], "notes": notes}

    def set_prep(self, sid: int, agenda=None, context=None) -> None:
        if agenda is not None:
            self._db.execute("UPDATE meeting_sessions SET agenda=? WHERE id=?", (str(agenda).strip()[:20000], sid))
        if context is not None:
            self._db.execute("UPDATE meeting_sessions SET context=? WHERE id=?", (str(context).strip()[:20000], sid))

    def _require(self):
        if not self._session:
            raise MeetingError("No meeting in progress")
        return self._session

    def sessions(self) -> list:
        return [{"id": r["id"], "title": r["title"], "startedAt": r["started_at"], "duration": r["duration_s"],
                 "noteCount": r["n"], "noteId": r["note_id"], "exportPath": r["export_path"]} for r in self._db.query(
            "SELECT s.*, (SELECT COUNT(*) FROM meeting_notes WHERE session_id=s.id) AS n "
            "FROM meeting_sessions s WHERE ended_at IS NOT NULL ORDER BY started_at DESC, id DESC")]

    def session(self, sid: int) -> dict:
        s = self._db.query_one("SELECT * FROM meeting_sessions WHERE id=?", (sid,))
        if not s:
            raise MeetingError("Session not found")
        notes = self._db.query("SELECT id, offset_s, text, created_at FROM meeting_notes WHERE session_id=? "
                               "ORDER BY offset_s, id", (sid,))
        return {"id": s["id"], "title": s["title"], "startedAt": s["started_at"], "duration": s["duration_s"],
                "agenda": s["agenda"], "context": s["context"], "fileStem": s["file_stem"], "noteId": s["note_id"],
                "exportPath": s["export_path"], "notes": [{"id": n["id"], "offset": n["offset_s"], "text": n["text"], "wall": n["created_at"]}
                          for n in notes]}

    def delete_session(self, sid: int) -> None:
        if self._session and self._session["id"] == sid:
            raise MeetingError("Stop the meeting before deleting it")
        self._db.execute("DELETE FROM meeting_sessions WHERE id=?", (sid,))
