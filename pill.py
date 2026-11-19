"""Floating control panel: timer, Pause, Stop (two clicks), quick note, your notes, and the AI chat.
Always on top and hidden from screen capture (see core/kwin.py). Talks to NOVA only through the same
dispatcher the web UI uses, so both windows always show the same meeting and the same chat."""
import html

from PySide6.QtCore import QEvent, QSize, QTimer, Qt
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QLayout, QLineEdit, QPushButton, QSizeGrip, QSizePolicy, QTextBrowser,
                               QVBoxLayout, QWidget)

from core.kwin import PILL_TITLE

STYLE = """
/* glass: a tinted translucent body, a bright edge and glass-like buttons (the compositor does not blur behind this window) */
#pill { background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 rgba(70,66,110,214), stop:0.5 rgba(34,36,56,222), stop:1 rgba(44,42,76,218));
        border: 1px solid rgba(255,255,255,78); border-radius: 22px; }
#panel { background: rgba(255,255,255,20); border: 1px solid rgba(255,255,255,46); border-radius: 14px; }
QLabel { color: #F2F3F8; font-size: 14px; }
#hint { color: rgba(242,243,248,150); font-size: 11px; }
QPushButton { background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 rgba(255,255,255,52), stop:1 rgba(255,255,255,16));
              color: #F2F3F8; border: 1px solid rgba(255,255,255,84); border-radius: 15px; padding: 5px 13px; }
QPushButton:hover { background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 rgba(255,255,255,82), stop:1 rgba(255,255,255,34)); border-color: rgba(255,255,255,130); }
QPushButton:pressed { background: rgba(255,255,255,26); }
QPushButton:checked { background: rgba(124,92,255,150); border-color: rgba(190,175,255,190); }
#add { background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 rgba(150,125,255,210), stop:1 rgba(110,80,255,150)); border-color: rgba(200,188,255,200); color: white; }
#stop { background: rgba(255,92,108,70); border-color: rgba(255,150,160,150); color: #FFC2C9; }
#stop[armed="true"] { background: rgba(255,80,98,230); border-color: rgba(255,170,178,230); color: white; }
QLineEdit { background: rgba(255,255,255,24); color: #F2F3F8; border: 1px solid rgba(255,255,255,84); border-radius: 12px; padding: 5px 10px; min-width: 260px;
            selection-background-color: rgba(124,92,255,190); }
QLineEdit:focus { border-color: rgba(190,175,255,230); }
QTextBrowser { background: transparent; color: #F2F3F8; border: none; font-size: 13px; }
QScrollBar:vertical { background: transparent; width: 8px; }
QScrollBar::handle:vertical { background: rgba(255,255,255,70); border-radius: 4px; min-height: 24px; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
"""


def _fmt(s: float) -> str:
    s = int(s)
    return f"{s // 3600}:{s % 3600 // 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60:02d}:{s % 60:02d}"


def _esc(text: str) -> str:
    return html.escape(text).replace("\n", "<br>")


FONT_STEP, FONT_MIN, FONT_MAX = 2, 12, 32
WINDOW_MAX = 16777215                  # Qt's "no maximum size"


class Pill(QWidget):
    PANEL_W = 400
    AI_MIN, AI_START = QSize(420, 380), QSize(520, 560)   # the AI panel can be dragged to any larger size

    def __init__(self, api, recording_state):
        super().__init__(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.Tool)
        self._api, self._rec_state = api, recording_state
        self._note_mode, self._standalone = False, False   # standalone: opened by the global shortcut with no meeting
        self._hold = False   # hidden on purpose while a screenshot is being taken (see hide_for_capture)
        self._stop_armed, self._job, self._streaming, self._pending_q = False, None, "", ""
        self.setWindowTitle(PILL_TITLE)   # the KWin script finds the pill by this exact title
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setStyleSheet(STYLE)
        self._ai_size = self.AI_START      # the size the AI panel was last dragged to (kept while NOVA runs)
        self._outer = QVBoxLayout(self)
        outer = self._outer
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSizeConstraint(QLayout.SizeConstraint.SetFixedSize)  # without the AI panel the window hugs its content
        frame = QFrame()
        frame.setObjectName("pill")
        outer.addWidget(frame)
        col = QVBoxLayout(frame)
        col.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)
        col.setContentsMargins(14, 8, 10, 8)
        col.setSpacing(6)

        row = QHBoxLayout()
        self.dot, self.time = QLabel("●"), QLabel("00:00")
        self.pause, self.stop = QPushButton("Pause"), QPushButton("Stop")
        self.stop.setObjectName("stop")
        self.add = QPushButton("+ Note")
        self.add.setObjectName("add")
        self.notes_btn, self.ai_btn = QPushButton("Notes"), QPushButton("AI")
        for b in (self.notes_btn, self.ai_btn):
            b.setCheckable(True)
        for w in (self.dot, self.time, self.pause, self.stop, self.add, self.notes_btn, self.ai_btn):
            row.addWidget(w)
        col.addLayout(row)

        self.edit = QLineEdit(placeholderText="Type a note, Enter to save, Esc to cancel")
        self.edit.hide()
        col.addWidget(self.edit)

        self.notes_panel = self._panel(col, 150)
        self.notes_view = self.notes_panel.findChild(QTextBrowser)
        self.ai_panel = self._panel(col, 210, resizable=True)
        self.ai_view = self.ai_panel.findChild(QTextBrowser)
        self.ai_info = QLabel("")
        self.ai_info.setObjectName("hint")
        self.ai_info.setWordWrap(True)
        self.ai_panel.layout().insertWidget(0, self.ai_info)
        ask = QHBoxLayout()
        self.ask = QLineEdit(placeholderText="Ask the AI…")
        self.ask.setMinimumWidth(150)
        self.send, self.listen = QPushButton("Send"), QPushButton("Listen")
        self.auto = QPushButton("Auto-answer")
        self.smaller, self.larger = QPushButton("A−"), QPushButton("A+")
        for b in (self.listen, self.auto):
            b.setCheckable(True)
        self.auto.setToolTip("Answer questions from the call by itself (speed and length: NOVA → Settings → Answers)")
        for w in (self.ask, self.send):
            ask.addWidget(w)
        self.ai_panel.layout().addLayout(ask)
        extra = QHBoxLayout()
        for w in (self.listen, self.auto, self.smaller, self.larger):
            extra.addWidget(w)
        extra.addStretch(1)
        extra.addWidget(QSizeGrip(self), 0, Qt.AlignmentFlag.AlignBottom | Qt.AlignmentFlag.AlignRight)   # drag to resize
        self.ai_panel.layout().addLayout(extra)

        self.pause.clicked.connect(self._toggle_pause)
        self.stop.clicked.connect(self._on_stop)
        self.add.clicked.connect(self.begin_note)
        self.notes_btn.toggled.connect(lambda on: self._show_panel("notes", on))
        self.ai_btn.toggled.connect(lambda on: self._show_panel("ai", on))
        self.edit.returnPressed.connect(self._save)
        self.edit.installEventFilter(self)
        self.ask.returnPressed.connect(lambda: self._ask(self.ask.text()))
        self.send.clicked.connect(lambda: self._ask(self.ask.text()))
        self.listen.toggled.connect(self._toggle_listen)
        self.auto.toggled.connect(lambda on: self._set_prefs(auto=on))
        self.smaller.clicked.connect(lambda: self._set_prefs(fontSize=self._prefs()["fontSize"] - FONT_STEP))
        self.larger.clicked.connect(lambda: self._set_prefs(fontSize=self._prefs()["fontSize"] + FONT_STEP))

        self._timer = QTimer(self, interval=500)
        self._timer.timeout.connect(self.refresh)
        self._timer.start()
        self._job_timer = QTimer(self, interval=300)
        self._job_timer.timeout.connect(self._poll_job)
        self._disarm = QTimer(self, singleShot=True, interval=3000)
        self._disarm.timeout.connect(self._disarm_stop)
        self.refresh()

    @staticmethod
    def _panel(col, height, resizable=False):
        f = QFrame()
        f.setObjectName("panel")
        v = QVBoxLayout(f)
        v.setContentsMargins(8, 6, 8, 6)
        b = QTextBrowser()
        b.setOpenLinks(False)
        b.setOpenExternalLinks(False)
        if resizable:                       # follows the window, which the user can drag to any size
            b.setMinimumHeight(height)
            b.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        else:
            f.setFixedWidth(Pill.PANEL_W)
            b.setFixedHeight(height)
        v.addWidget(b)
        f.hide()
        col.addWidget(f)
        return f

    # ---- backend access
    def _call(self, method, **payload):
        r = self._api.call(method, payload)
        if not r["ok"]:
            raise RuntimeError(r["error"])
        return r["data"]

    def _state(self) -> dict:
        try:
            return self._call("meeting.state")
        except RuntimeError:
            return {"state": "idle", "sessionId": None, "title": "", "elapsed": 0}

    # ---- state
    def refresh(self):
        st = self._state()
        active = st["state"] != "idle"
        if self._note_mode and not active and not self._standalone:
            self._end_note()   # the meeting ended while the note box was open: close it too
        if not active:
            for b in (self.notes_btn, self.ai_btn):
                b.blockSignals(True); b.setChecked(False); b.blockSignals(False)
            self.notes_panel.hide(); self.ai_panel.hide()
            self._fit_window()
            self._disarm_stop()
        rec = self._rec_state()["status"] == "recording"
        self.dot.setStyleSheet(f"color: {'#FF5C6C' if rec else '#3DD68C' if st['state'] == 'running' else '#B4BBD0'};")
        self.time.setText(_fmt(st["elapsed"]) if active else "Quick note")
        for w in (self.pause, self.stop, self.notes_btn):
            w.setVisible(active)
        self.pause.setText("Resume" if st["state"] == "paused" else "Pause")
        if self.notes_panel.isVisible():
            self._render_notes(st)
        if self.ai_panel.isVisible():
            self._render_info()
            self._follow_backend_answer()
            self.auto.blockSignals(True); self.auto.setChecked(self._prefs()["auto"]); self.auto.blockSignals(False)
        if self._hold:
            return
        if (active or self._note_mode) and not self.isVisible():
            self.show()
        elif not active and not self._note_mode and self.isVisible():
            self.hide()

    def hide_for_capture(self, ms: int = 3000):
        """Screenshot tools ignore KWin's capture exclusion, so step out of the way until they are done."""
        if not self.isVisible():
            return
        self._hold = True
        self.hide()
        QTimer.singleShot(ms, self._release_hold)

    def _release_hold(self):
        self._hold = False
        self.refresh()

    def _toggle_pause(self):
        try:
            self._call("meeting.resume" if self._state()["state"] == "paused" else "meeting.pause")
        except RuntimeError:
            pass
        self.refresh()

    # ---- stop: two clicks so a stray click never ends a meeting
    def _on_stop(self):
        if not self._stop_armed:
            self._stop_armed = True
            self.stop.setText("Stop & save?")
            self.stop.setProperty("armed", True)
            self.stop.style().unpolish(self.stop); self.stop.style().polish(self.stop)
            self._disarm.start()
            return
        self._disarm_stop()
        try:
            self._call("meeting.stop")
        except RuntimeError as e:
            self.time.setText(str(e)[:40])
        self.refresh()

    def _disarm_stop(self):
        self._stop_armed = False
        self.stop.setText("Stop")
        self.stop.setProperty("armed", False)
        self.stop.style().unpolish(self.stop); self.stop.style().polish(self.stop)

    # ---- panels
    def _show_panel(self, which: str, on: bool):
        other = self.ai_btn if which == "notes" else self.notes_btn
        if on:
            other.blockSignals(True); other.setChecked(False); other.blockSignals(False)
            (self.ai_panel if which == "notes" else self.notes_panel).hide()
        panel = self.notes_panel if which == "notes" else self.ai_panel
        panel.setVisible(on)
        self._fit_window()
        if on and which == "notes":
            self._render_notes(self._state())
        if on and which == "ai":
            self._render_info()
            self._render_chat()
            self.ask.setFocus()
            self.activateWindow()

    def _fit_window(self):
        """Compact: the window hugs its content. With the AI panel open the user sizes it: it keeps the size last dragged to."""
        if self.ai_panel.isVisible():
            size = self._ai_size.expandedTo(self.AI_MIN)      # read first: raising the minimum below resizes the window at once
            self._outer.setSizeConstraint(QLayout.SizeConstraint.SetDefaultConstraint)
            self.setMinimumSize(self.AI_MIN)
            self.setMaximumSize(WINDOW_MAX, WINDOW_MAX)
            self.resize(size)
        else:
            self.setMinimumSize(0, 0)
            self._outer.setSizeConstraint(QLayout.SizeConstraint.SetFixedSize)

    def resizeEvent(self, e):
        if self.ai_panel.isVisible():
            self._ai_size = e.size()
        super().resizeEvent(e)

    def _render_notes(self, st):
        if st["sessionId"] is None:
            return
        try:
            notes = self._call("meeting.session", id=st["sessionId"])["notes"]
        except RuntimeError:
            return
        if not notes:
            self.notes_view.setHtml("<i style='color:#B4BBD0'>No notes yet. Press + Note.</i>")
            return
        rows = "".join(f"<p style='margin:3px 0'><span style='color:#B7A8FF'>{_fmt(n['offset'])}</span> {_esc(n['text'])}</p>"
                       for n in reversed(notes[-30:]))
        self.notes_view.setHtml(rows)

    def _render_info(self):
        try:
            c = self._call("ai.context")
        except RuntimeError:
            return
        if not c["ready"]:
            self.ai_info.setText("No AI key yet — add one in NOVA → Assistant → Setup.")
            return
        parts = [x for x in (
            "agenda" if c["agenda"] else "", "background" if c["context"] else "",
            f"{c['prepNotes']} prep note{'s' if c['prepNotes'] != 1 else ''}" if c["prepNotes"] else "",
            f"{c['liveNotes']} live note{'s' if c['liveNotes'] != 1 else ''}" if c["liveNotes"] else "",
            f"{c['transcriptLines']} lines heard" if c["listening"] or c["transcriptLines"] else "") if x]
        hearing = ""
        try:
            ls = self._call("ai.listen.state")
            if any(ls["listening"].values()):
                ago = ls.get("heardAgo")
                hearing = "\nListening to your computer's sound — " + ("nothing heard yet" if ago is None else "hearing the call" if ago < 8 else f"last heard {int(ago)} s ago")
        except (RuntimeError, KeyError):
            pass
        self.ai_info.setText(f"{c['provider']} · {c['model']}\nSees: " + (", ".join(parts) or "nothing yet (just your question)") + hearing)

    def _render_chat(self):
        try:
            history = self._call("ai.history")
        except RuntimeError:
            return
        blocks = [f"<p style='margin:5px 0'><b style='color:{'#B7A8FF' if m['role'] == 'user' else '#3DD68C'}'>"
                  f"{'You' if m['role'] == 'user' else 'AI'}</b><br>{_esc(m['content'])}</p>" for m in history[-8:]]
        if self._job is not None:   # the question being answered right now is not in the history yet
            blocks.append(f"<p style='margin:5px 0'><b style='color:#B7A8FF'>You</b><br>{_esc(self._pending_q)}</p>")
            blocks.append(f"<p style='margin:5px 0'><b style='color:#3DD68C'>AI</b><br>{_esc(self._streaming) or '…'}</p>")
        self.ai_view.setStyleSheet(f"font-size: {self._prefs()['fontSize']}px;")
        self.ai_view.setHtml("".join(blocks) or "<i style='color:#B4BBD0'>Ask something, or turn on Listen: questions on the call are answered automatically.</i>")
        sb = self.ai_view.verticalScrollBar()
        sb.setValue(sb.maximum())

    def _prefs(self) -> dict:
        try:
            return self._call("ai.answerPrefs.get")
        except RuntimeError:
            return {"auto": True, "speed": "instant", "length": "brief", "fontSize": 16}

    def _set_prefs(self, **patch):
        if "fontSize" in patch:
            patch["fontSize"] = min(max(patch["fontSize"], FONT_MIN), FONT_MAX)
        try:
            self._call("ai.answerPrefs.set", prefs=patch)
        except RuntimeError as e:
            self.ai_info.setText(str(e))
        self._render_chat()

    def _follow_backend_answer(self):
        """An answer NOVA started by itself (a question heard on the call): show the question and follow the answer."""
        if self._job is not None:
            return
        try:
            current = self._call("ai.current")
        except RuntimeError:
            return
        if current:
            self._job, self._streaming, self._pending_q = current["jobId"], "", current["question"]
            self._job_timer.start()
            self._render_chat()

    def _ask(self, text: str, transcript: bool = False):
        text = text.strip()
        if not text or self._job is not None:
            return
        try:
            self._job = self._call("ai.send", text=text, transcript=transcript or self.listen.isChecked())["jobId"]
        except RuntimeError as e:
            self.ai_view.append(f"<p style='color:#FF5C6C'>{_esc(str(e))}</p>")
            return
        self.ask.clear()
        self._streaming = ""
        self._pending_q = text
        self._job_timer.start()
        self._render_chat()

    def _poll_job(self):
        if self._job is None:
            self._job_timer.stop()
            return
        try:
            j = self._call("ai.poll", jobId=self._job)
        except RuntimeError:
            self._job = None
            self._job_timer.stop()
            return
        self._streaming = j["text"]
        if j["status"] != "running":
            self._job, err = None, j["error"]
            self._job_timer.stop()
            self._render_chat()
            if err:
                self.ai_view.append(f"<p style='color:#FF5C6C'>{_esc(err)}</p>")
        else:
            self._render_chat()

    def _toggle_listen(self, on: bool):
        try:
            self._call("ai.listen.start", them=True, me=False) if on else self._call("ai.listen.stop")
        except RuntimeError as e:
            self.listen.blockSignals(True); self.listen.setChecked(False); self.listen.blockSignals(False)
            self.ai_info.setText(str(e))

    # ---- quick notes
    def begin_note(self):
        self._note_mode = True
        self._standalone = self._state()["state"] == "idle"
        self.edit.show()
        self.refresh()
        self.show()
        self.raise_()
        self.activateWindow()
        self.edit.setFocus()

    def _end_note(self):
        self._note_mode = False
        self._standalone = False
        self.edit.clear()
        self.edit.hide()
        self.refresh()

    def _save(self):
        text = self.edit.text().strip()
        if text:
            try:
                if self._state()["state"] != "idle":
                    self._call("meeting.addNote", text=text)
                else:
                    self._call("notes.create", title="Quick note", body=text)
            except RuntimeError:
                return  # keep the text so nothing is lost
        self._end_note()

    def eventFilter(self, obj, event):
        # clicking elsewhere with nothing typed collapses the box (and the pill, if no meeting is running)
        if obj is self.edit and event.type() == QEvent.Type.FocusOut and self._note_mode and not self.edit.text().strip():
            QTimer.singleShot(150, lambda: self._note_mode and not self.edit.hasFocus() and self._end_note())
        return super().eventFilter(obj, event)

    def keyPressEvent(self, e):
        if e.key() == Qt.Key.Key_Escape and self._note_mode:
            self._end_note()
        else:
            super().keyPressEvent(e)

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton and self.windowHandle():
            self.windowHandle().startSystemMove()  # drag anywhere on the pill
