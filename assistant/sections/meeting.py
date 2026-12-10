"""Meetings: "start a meeting", "add budget to the meeting notes", "pause the meeting", "stop the meeting", "summarise my last meeting"."""
from assistant.sections.base import SectionBase
from assistant.sections.match import count, minutes, snippet
from assistant.toolkit import ToolResult, _t

MAX_NOTE, SUMMARY_NOTES = 2000, 6


class Meeting(SectionBase):
    TOOLS = (
        _t("start_meeting", "start a meeting session in NOVA's Meeting page (title optional); notes can then be added to it", "act", title=(str, "")),
        _t("stop_meeting", "stop the running meeting and save its notes", "confirm"),
        _t("pause_meeting", "pause the running meeting's timer", "act"),
        _t("resume_meeting", "resume a paused meeting", "act"),
        _t("add_meeting_note", "add a note to the meeting that is running now (it is stamped with the time into the meeting)", "act", content=str),
        _t("meeting_status", "is a meeting running, its title and how long it has been going", "read"),
        _t("last_meeting_summary", "the most recent finished meeting: title, length and its notes", "read"),
    )
    ASK = {"stop_meeting": "Stop the meeting and save its notes?"}

    def start_meeting(self, title: str = "") -> ToolResult:
        state = self.api("meeting.start", {"title": title.strip()})
        name = state.get("title") or "Meeting"
        return ToolResult(True, f"Started the meeting {name}.", f"Started {name}.")

    def stop_meeting(self) -> ToolResult:
        done = self.api("meeting.stop")
        saved = "Notes saved." if not done.get("outputError") else "But I couldn't save the meeting files."
        return ToolResult(True, f"The meeting ended after {minutes(done.get('duration'))}. {saved}")

    def pause_meeting(self) -> ToolResult:
        self.api("meeting.pause")
        return ToolResult(True, "Meeting paused.")

    def resume_meeting(self) -> ToolResult:
        self.api("meeting.resume")
        return ToolResult(True, "Meeting resumed.")

    def add_meeting_note(self, content: str) -> ToolResult:
        text = content.strip()[:MAX_NOTE]
        added = self.api("meeting.addNote", {"text": text})
        return ToolResult(True, f"Added to the meeting notes at {minutes(added.get('offset'))} in: {snippet(text, 80)}", "Added to the meeting notes.")

    def meeting_status(self) -> ToolResult:
        s = self.api("meeting.state")
        if s.get("state") == "idle":
            return ToolResult(True, "No meeting is running.")
        verb = "is paused" if s["state"] == "paused" else "is running"
        return ToolResult(True, f"The meeting {s.get('title') or 'Meeting'} {verb}, {minutes(s.get('elapsed'))} in.")

    def last_meeting_summary(self) -> ToolResult:
        sessions = self.api("meeting.sessions")
        if not sessions:
            return ToolResult(True, "You have no finished meetings yet.")
        last = self.api("meeting.session", {"id": sessions[0]["id"]})
        notes = last.get("notes", [])
        head = f"Your last meeting, {last['title']}, ran {minutes(last.get('duration'))} and has {count(len(notes), 'note')}."
        lines = "; ".join(f"{minutes(n['offset'])} in: {snippet(n['text'], 120)}" for n in notes[:SUMMARY_NOTES])
        return ToolResult(True, f"{head} Notes: {lines}" if lines else head, head)
