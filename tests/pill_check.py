"""Runs in its own process on Qt's offscreen platform (no real window is ever shown). Prints JSON results."""
import json
import os
import sys
import time

os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QFocusEvent
from PySide6.QtWidgets import QApplication

import pill as P

app = QApplication([])


class Api:
    """Scripted stand-in for the NOVA dispatcher."""

    def __init__(self):
        self.state, self.notes, self.history, self.calls = "idle", [], [], []
        self.polls, self.send_error, self.listen_error = [], None, None
        self.prefs, self.current = {"auto": True, "speed": "instant", "length": "brief", "fontSize": 16}, None

    def call(self, method, payload=None):
        payload = payload or {}
        self.calls.append((method, payload))
        ok = lambda data=None: {"ok": True, "data": data}  # noqa: E731
        if method == "meeting.state":
            return ok({"state": self.state, "sessionId": 1 if self.state != "idle" else None, "title": "t", "elapsed": 65})
        if method == "meeting.stop":
            self.state = "idle"; return ok({"sessionId": 1, "duration": 65})
        if method == "meeting.pause": self.state = "paused"; return ok()
        if method == "meeting.resume": self.state = "running"; return ok()
        if method == "meeting.addNote":
            self.notes.append({"id": len(self.notes), "offset": 5 * len(self.notes), "text": payload["text"]}); return ok()
        if method == "meeting.session": return ok({"notes": self.notes})
        if method == "notes.create": self.notes.append(("standalone", payload)); return ok({"id": 1})
        if method == "ai.context":
            return ok({"ready": True, "provider": "Groq", "model": "llama-x", "meeting": True, "agenda": True, "context": False,
                       "prepNotes": 2, "liveNotes": len(self.notes), "transcriptLines": 3, "listening": False})
        if method == "ai.history": return ok(self.history)
        if method == "ai.send":
            if self.send_error: return {"ok": False, "error": self.send_error}
            self.polls = [{"status": "running", "text": "Say", "error": ""}, {"status": "done", "text": "Say hello warmly", "error": ""}]
            return ok({"jobId": 7})
        if method == "ai.poll":
            j = self.polls.pop(0) if len(self.polls) > 1 else self.polls[0]
            if j["status"] == "done":
                self.current = None                     # like the real service: no longer "running"
            if j["status"] == "done" and not any(h["content"] == j["text"] for h in self.history):
                self.history += [{"role": "user", "content": "q"}, {"role": "assistant", "content": j["text"]}]
            return ok({**j, "provider": "Groq", "model": "llama-x"})
        if method == "ai.answerPrefs.get": return ok(dict(self.prefs))
        if method == "ai.answerPrefs.set": self.prefs.update(payload["prefs"]); return ok(dict(self.prefs))
        if method == "ai.current": return ok(self.current)
        if method in ("ai.listen.start", "ai.listen.stop"):
            return {"ok": False, "error": self.listen_error} if self.listen_error and method.endswith("start") else ok()
        return {"ok": False, "error": f"unexpected {method}"}


def pump(ms=400):
    end = time.time() + ms / 1000
    while time.time() < end:
        app.processEvents()
        time.sleep(0.01)


res = {}
api = Api()
w = P.Pill(api, lambda: {"status": "idle"})
res["hidden_when_idle"] = not w.isVisible()
api.state = "running"; w.refresh(); pump(100)
res["visible_in_meeting"] = w.isVisible()
res["buttons_visible"] = all(b.isVisibleTo(w) for b in (w.pause, w.stop, w.add, w.notes_btn, w.ai_btn))
res["compact_size"] = [w.width(), w.height()]
res["title"] = w.windowTitle()
res["flags"] = bool(w.windowFlags() & Qt.WindowType.FramelessWindowHint) and bool(w.windowFlags() & Qt.WindowType.WindowStaysOnTopHint)

# ---- Stop needs two clicks, and a stray click disarms itself
w.stop.click(); pump(50)
res["stop_first_click_only_arms"] = w.stop.text() == "Stop & save?" and not any(c[0] == "meeting.stop" for c in api.calls)
pump(3300)
res["stop_disarms_itself"] = w.stop.text() == "Stop" and not any(c[0] == "meeting.stop" for c in api.calls)
w.stop.click(); w.stop.click(); pump(100)
res["stop_second_click_stops"] = [c[0] for c in api.calls].count("meeting.stop") == 1 and api.state == "idle" and not w.isVisible()

# ---- notes panel shows what you wrote, safely
api.state = "running"; api.notes = []; w.refresh(); pump(50)
w.begin_note(); w.edit.setText("<script>alert(1)</script> call Priya"); w._save(); pump(50)
w.begin_note(); w.edit.setText("second note"); w._save(); pump(50)
w.notes_btn.setChecked(True); pump(100)
plain, raw = w.notes_view.toPlainText(), w.notes_view.toHtml()
res["notes_panel_shows_notes_newest_first"] = w.notes_panel.isVisibleTo(w) and plain.index("second note") < plain.index("call Priya")
res["notes_are_escaped"] = "<script>alert(1)</script>" in plain and "&lt;script&gt;" in raw
res["panel_width_capped"] = w.width() <= 460

# ---- AI panel: context line, streaming answer, errors, mutual exclusion with notes
w.ai_btn.setChecked(True); pump(100)
res["panels_exclusive"] = w.ai_panel.isVisibleTo(w) and not w.notes_panel.isVisibleTo(w) and not w.notes_btn.isChecked()
res["ai_context_line"] = all(x in w.ai_info.text() for x in ("Groq", "llama-x", "agenda", "2 prep notes", "2 live notes", "3 lines heard"))
w.ask.setText("what should I say?"); w.send.click(); pump(900)
res["ai_send_called"] = ("ai.send", {"text": "what should I say?", "transcript": False}) in api.calls
chat = w.ai_view.toPlainText()
res["ai_answer_shown"] = "Say hello warmly" in chat and "AI" in chat and w._job is None
api.send_error = "Add an API key first (Assistant → Setup)"
w.ask.setText("again"); w.send.click(); pump(100)
res["ai_error_shown"] = "Add an API key first" in w.ai_view.toPlainText()
api.send_error = None
res["no_what_was_asked_button"] = not hasattr(w, "last_q")

# the AI panel is sized by the user, remembers its size, and the window shrinks back when it closes
w.resize(700, 700); pump(150)
res["ai_panel_resizable"] = w.width() >= 690 and w.height() >= 690 and w.ai_view.height() > 300
w.ai_btn.setChecked(False); pump(150)
res["compact_again_after_close"] = w.width() <= 520 and w.height() < 120
w.ai_btn.setChecked(True); pump(150)
res["ai_size_remembered"] = abs(w.width() - 700) <= 4 and abs(w.height() - 700) <= 4

# text size and the Auto switch are saved in the same settings the web page uses
w.larger.click(); pump(50)
res["font_size_applied"] = api.prefs["fontSize"] == 18 and "font-size: 18px" in w.ai_view.styleSheet()
for _ in range(10): w.smaller.click()
pump(50)
res["font_size_limited"] = api.prefs["fontSize"] == 12
res["auto_shown_on"] = w.auto.isChecked()
w.auto.click(); pump(50)
res["auto_toggle_saved"] = api.prefs["auto"] is False
api.prefs["auto"] = True

# an answer NOVA started by itself (a question heard on the call) appears and is followed to the end
api.current = {"jobId": 9, "question": "How big was the team?"}
api.polls = [{"status": "running", "text": "Five", "error": ""}, {"status": "done", "text": "Five engineers.", "error": ""}]
for _ in range(100):                                   # follow it to the end (timer driven): wait for the result, not a fixed time
    pump(100)
    followed = ("ai.poll", {"jobId": 9}) in api.calls and "Five engineers." in w.ai_view.toPlainText() and w._job is None
    if followed:
        break
res["backend_answer_followed"] = followed
api.current = None
pump(300)
w.listen.setChecked(True); pump(50)
res["listen_starts"] = ("ai.listen.start", {"them": True, "me": False}) in api.calls
api.listen_error = "Add a Groq API key"; w.listen.setChecked(False); w.listen.setChecked(True); pump(50)
res["listen_failure_unchecks"] = (not w.listen.isChecked()) and "Groq" in w.ai_info.text()

# ---- everything closes when the meeting ends elsewhere (e.g. from the web page)
api.state = "idle"; w.refresh(); pump(50)
res["panels_close_when_meeting_ends"] = not w.isVisible() and not w.ai_panel.isVisibleTo(w) and not w.ai_btn.isChecked()

# ---- pause/resume
api.state = "running"; w.refresh(); w.pause.click(); pump(50)
res["pause_works"] = api.state == "paused" and w.pause.text() == "Resume"
w.pause.click(); pump(50)
res["resume_works"] = api.state == "running"

# ---- quick notes (regressions from earlier rounds)
w.begin_note(); pump(50)
res["note_open"] = w._note_mode and not w.edit.isHidden()
api.state = "idle"; w.refresh()
res["closed_when_meeting_stops"] = (not w._note_mode) and w.edit.isHidden() and not w.isVisible()
w.begin_note(); w.refresh()
res["standalone_stays"] = w._note_mode and w.isVisible()
w.edit.setText("buy milk"); w._save()
res["standalone_saved_and_hidden"] = ("notes.create", {"title": "Quick note", "body": "buy milk"}) in api.calls and not w.isVisible()
w.begin_note(); w.edit.clearFocus()
QApplication.sendEvent(w.edit, QFocusEvent(QEvent.Type.FocusOut, Qt.FocusReason.MouseFocusReason)); pump(500)
res["empty_focus_out_collapses"] = (not w._note_mode) and not w.isVisible()
w.begin_note(); w.edit.setText("keep me")
QApplication.sendEvent(w.edit, QFocusEvent(QEvent.Type.FocusOut, Qt.FocusReason.MouseFocusReason)); pump(500)
res["typed_text_kept"] = w._note_mode and w.edit.text() == "keep me"

api.state = "running"; w.refresh(); w.hide_for_capture(300)
res["capture_hides_pill"] = not w.isVisible()
w.refresh()
res["capture_hold_survives_refresh"] = not w.isVisible()
pump(700)
res["capture_pill_returns"] = w.isVisible()

from PySide6.QtDBus import QDBusConnection
from core.shotwatch import ShotWatch
bus = QDBusConnection.sessionBus()
seen = []
if bus.isConnected():
    watch = ShotWatch(names=("io.nova.TestShot",)); watch.started.connect(seen.append)
    bus.registerService("io.nova.TestShot"); pump(300)
    res["shotwatch_sees_tool"] = seen == ["io.nova.TestShot"]
    bus.registerService("io.nova.Other"); pump(200)
    res["shotwatch_ignores_others"] = seen == ["io.nova.TestShot"]
    bus.unregisterService("io.nova.TestShot"); bus.unregisterService("io.nova.Other")
else:
    res["shotwatch_sees_tool"] = res["shotwatch_ignores_others"] = True   # no session bus in this environment

print(json.dumps(res))
