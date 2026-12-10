"""Runs under the offscreen Qt platform (see test_assistant_overlay.py); prints one JSON line of results. Uses a stand-in for the web
page so no browser engine is needed: what matters here is what Python tells the page and how it reacts to the page."""
import json
import os
import sys
from pathlib import Path

os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtWidgets import QApplication, QWidget

import assistant.overlay as ov
from core.kwin import ASSISTANT_TITLE

app = QApplication([])


class FakePanel(QObject):
    command = Signal(str, dict)

    def __init__(self):
        super().__init__()
        self.js = []

    def run(self, js):
        self.js.append(js)


class FakeTab(QObject):
    closed = Signal()

    def __init__(self):
        super().__init__()
        self.widget, self.loaded, self.allow = QWidget(), [], True

    def load(self, url):
        self.loaded.append(url)
        return self.allow


def make(auto_hide, tab_factory=None):
    panel = FakePanel()
    return ov.AssistantOverlay(auto_hide=auto_hide, panel=panel, tab_factory=tab_factory), panel


def settle(ms=420):
    import time
    end = time.time() + ms / 1000
    while time.time() < end:
        app.processEvents()
        time.sleep(0.01)


def last(panel, n=1):
    return panel.js[-n:]


r = {}
# ---- Siri mode ----
o, p = make(True)
r["title_and_on_top"] = o.windowTitle() == ASSISTANT_TITLE and bool(o.windowFlags() & Qt.WindowType.WindowStaysOnTopHint)
r["hidden_at_start"] = not o.isVisible()
for kind, text in [("idle", ""), ("loading", ""), ("ignored", "private chatter"), ("level", "0.5")]:
    o.event.emit(kind, text)
app.processEvents()
r["stays_hidden_for_idle_and_chatter"] = not o.isVisible() and not o.turns
r["chatter_never_sent_to_page"] = not any("private chatter" in j for j in p.js)

o.event.emit("wake", ""); app.processEvents()
r["wake_shows_and_listens"] = o.isVisible() and o.state == "listening" and 'nova.set("listening")' in p.js[-1]
o.event.emit("heard", "open <b>youtube</b>"); app.processEvents()
r["heard_adds_user_turn_and_thinks"] = o.state == "thinking" and list(o.turns) == [("you", "open <b>youtube</b>")]
r["text_goes_to_page_as_json_not_html"] = any(j == 'nova.turn("you", "open <b>youtube</b>");' for j in p.js)
o.event.emit("reply", "Opening YouTube"); app.processEvents()
r["reply_speaks"] = o.state == "speaking" and o.turns[-1] == ("nova", "Opening YouTube")
o.event.emit("listening", ""); app.processEvents()
r["follow_up_listens_and_keeps_history"] = o.state == "listening" and len(o.turns) == 2 and o.isVisible()
o.event.emit("heard", "and what time is it"); o.event.emit("error", "Sorry"); app.processEvents()
r["error_state"] = o.state == "error" and o.turns[-1] == ("err", "Sorry")
o.event.emit("level", "0.8"); r["level_forwarded"] = last(p)[0] == "nova.level(0.8);"
o.event.emit("end", ""); app.processEvents()
r["end_starts_fade"] = any("nova.hide()" in j for j in p.js)
o._really_hide(); app.processEvents()
r["hidden_after_fade"] = not o.isVisible() and o.state == "idle"
o.event.emit("wake", ""); app.processEvents()
r["new_conversation_starts_clean"] = o.isVisible() and not o.turns and any("nova.clear()" in j for j in p.js)
o.event.emit("failed", "Microphone stopped"); app.processEvents()
r["failure_shown"] = o.state == "failed" and 'nova.set("failed", "Microphone stopped")' in p.js[-1]
o._settle(); r["timer_hides"] = any(j == 'nova.hide();' for j in p.js)

o4, p4 = make(True)
o4.event.emit("greet", "Good evening. What can I do for you?"); app.processEvents()
r["greeting_opens_the_window_and_is_shown_as_nova_speaking"] = (o4.isVisible() and o4.state == "speaking" and list(o4.turns) == [("nova", "Good evening. What can I do for you?")]
                                                                 and 'nova.turn("nova", "Good evening. What can I do for you?");' in p4.js)
o4.event.emit("listening", ""); app.processEvents()
r["then_it_listens_with_the_greeting_still_on_screen"] = o4.state == "listening" and len(o4.turns) == 1
o4.event.emit("heard", "open youtube"); o4.event.emit("reply", "Opening YouTube"); app.processEvents()
r["the_request_continues_the_same_chat"] = [t[0] for t in o4.turns] == ["nova", "you", "nova"]

# ---- progress while Nova hears / understands ----
o7, p7 = make(True)
o7.event.emit("working", "One moment"); app.processEvents()
r["progress_alone_never_opens_a_hidden_window"] = not o7.isVisible()
o7.event.emit("greet", "Hi"); o7.event.emit("working", "One moment"); app.processEvents()
r["inside_a_conversation_it_shows_the_thinking_animation_with_its_label"] = o7.isVisible() and o7.state == "thinking" and 'nova.set("thinking", "One moment");' in p7.js
o7.event.emit("listening", ""); app.processEvents()
r["and_goes_back_to_listening_when_nothing_came_of_it"] = o7.state == "listening"

# ---- page -> python ----
o2, p2 = make(True)
got = []
o2.typed.connect(got.append)
p2.command.emit("typed", {"text": "  mute  "}); p2.command.emit("typed", {"text": "   "}); p2.command.emit("typed", {"text": "x" * 900})
r["typed_trimmed_and_bounded"] = got[0] == "mute" and len(got) == 2 and len(got[1]) == ov.MAX_TYPED_CHARS
stops = []
o2.stop_requested.connect(lambda: stops.append(1))
p2.command.emit("close", {}); r["mic_button_and_esc_silence_nova"] = stops == [1]
p2.command.emit("size", {"h": "333.4"}); r["window_follows_page_height"] = o2.height() == 333
p2.command.emit("size", {"h": "99999"}); r["height_capped"] = o2.height() == o2._max_height() <= ov.MAX_HEIGHT
p2.command.emit("size", {"h": "junk"}); r["bad_height_ignored"] = o2.height() == o2._max_height()
o2.event.emit("wake", ""); p2.command.emit("close", {}); app.processEvents()
r["close_dismisses_in_siri_mode"] = any("nova.hide()" in j for j in p2.js)

# ---- the browser tab under the conversation ----
tabs = []
o5, p5 = make(True, tab_factory=lambda: (tabs.append(FakeTab()) or tabs[-1]))
p5.command.emit("size", {"h": "180"}); app.processEvents()
r["window_is_just_the_box_at_first"] = o5.height() == 180 and not o5.tab_open()
o5.page_requested.emit("https://www.google.com/search?q=linux"); settle()
r["a_page_request_opens_the_window_and_the_tab"] = o5.isVisible() and tabs[0].loaded == ["https://www.google.com/search?q=linux"] and o5.tab_open()
r["the_window_grows_by_the_tab"] = o5.height() == 180 + o5.tab_target() + ov.PAD
p5.command.emit("size", {"h": "260"}); app.processEvents()
r["a_longer_answer_grows_the_box_and_the_tab_stays"] = o5.height() == 260 + o5.tab_target() + ov.PAD
o5.event.emit("end", ""); settle(100)
r["the_window_stays_open_while_you_read_the_page"] = o5.isVisible() and o5.tab_open()
o5._settle(); r["even_when_the_timer_runs_out"] = o5.isVisible() and o5.tab_open()
o5.event.emit("heard", "something else"); settle()
r["a_new_request_closes_the_old_tab"] = not o5.tab_open() and o5.height() == 260
o5.show_page("https://example.org/"); settle(); tabs[0].closed.emit(); settle()
r["the_tabs_close_button_shrinks_the_window_back"] = not o5.tab_open() and o5.height() == 260
tabs[0].allow = False; o5.show_page("https://192.168.0.1/"); settle()
r["a_page_the_tab_refuses_opens_nothing"] = not o5.tab_open()
o5.show_page("https://example.org/b"); settle(); o5.dismiss(); settle(400)
r["dismissing_closes_everything"] = not o5.isVisible() and not o5.tab_open()

# ---- the window follows its content: wider for a long answer, widest with a page open ----
o8, p8 = make(True, tab_factory=lambda: FakeTab())
o8.event.emit("wake", ""); app.processEvents()
r["starts_at_the_base_width"] = o8.width() == ov.BASE_WIDTH
p8.command.emit("size", {"h": "200", "w": str(ov.WIDE_WIDTH)}); app.processEvents()
r["a_long_answer_widens_the_window"] = o8.width() == ov.WIDE_WIDTH
p8.command.emit("size", {"h": "200", "w": "99999"}); app.processEvents()
r["the_requested_width_is_bounded"] = o8.width() == ov.WIDE_WIDTH
p8.command.emit("size", {"h": "200", "w": "junk"}); app.processEvents()
r["a_bad_width_is_ignored"] = o8.width() == ov.WIDE_WIDTH
p8.command.emit("size", {"h": "200", "w": str(ov.BASE_WIDTH)}); app.processEvents()
r["a_short_answer_narrows_it_again"] = o8.width() == ov.BASE_WIDTH
o8.show_page("https://example.org/"); settle()
r["a_page_widens_the_window_for_the_page"] = o8.width() == o8._tab_width() > ov.BASE_WIDTH
r["the_page_is_told_it_is_joined_to_the_card"] = any(j == "nova.joined(true);" for j in p8.js)
r["the_page_is_told_how_much_room_the_screen_has"] = any(j.startswith("nova.limits(") for j in p8.js)
o8.close_page(); settle()
r["closing_the_page_gives_the_width_back"] = o8.width() == ov.BASE_WIDTH and any(j == "nova.joined(false);" for j in p8.js)
a = o8._area()
r["never_wider_than_the_screen"] = a is None or o8._tab_width() <= a.width() - 2 * ov.SCREEN_MARGIN
r["never_taller_than_the_screen"] = a is None or o8._max_height() <= a.height() - 2 * ov.SCREEN_MARGIN

# ---- closing: never while Nova is working, always when the user says so ----
o9, p9 = make(True)
o9.event.emit("wake", ""); o9.event.emit("heard", "something long"); app.processEvents()
o9._settle(); settle(100)
r["the_window_never_closes_while_nova_is_thinking"] = o9.isVisible() and o9.state == "thinking" and not any(j == "nova.hide();" for j in p9.js)
o9.event.emit("reply", "an answer"); app.processEvents()
o9._settle(); settle(100)
r["nor_while_she_is_speaking"] = o9.isVisible() and o9.state == "speaking" and not any(j == "nova.hide();" for j in p9.js)
r["the_safety_net_for_a_dead_voice_thread_is_generous"] = ov.BUSY_HIDE_MS >= 300000
o9.event.emit("listening", ""); app.processEvents()
settle(450)
r["an_open_conversation_has_no_timer_and_stays_open"] = o9.isVisible() and not o9._timer.isActive() and o9.state == "listening"
o9.event.emit("heard", "another task"); o9.event.emit("reply", "done"); o9.event.emit("listening", ""); app.processEvents()
r["and_after_every_task_too"] = o9.isVisible() and not o9._timer.isActive()
o9.event.emit("end", "explicit"); settle(450)
r["until_she_is_told_to_close"] = not o9.isVisible()
tabs10 = []
o10, p10 = make(True, tab_factory=lambda: (tabs10.append(FakeTab()) or tabs10[-1]))
o10.show_page("https://example.org/"); settle()
o10.event.emit("end", ""); settle(100)
r["silence_leaves_a_page_open_for_reading"] = o10.isVisible() and o10.tab_open()
o10.event.emit("end", "explicit"); settle(450)
r["but_an_explicit_close_closes_it_page_and_all"] = not o10.isVisible() and not o10.tab_open()

# ---- warming up the tab ----
warm = []
o6, p6 = make(True, tab_factory=lambda: (warm.append(FakeTab()) or warm[-1]))
o6.prepare_tab(); app.processEvents()
r["the_tab_can_be_created_ahead_of_time_without_showing"] = len(warm) == 1 and not o6.tab_open() and not o6.isVisible() and warm[0].loaded == []
o6.show_page("https://example.org/"); settle()
r["and_the_first_search_then_just_opens_it"] = len(warm) == 1 and o6.tab_open() and warm[0].loaded == ["https://example.org/"]

# ---- stand-alone mode: stays put, close quits ----
o3, p3 = make(False)
quits = []
o3.quit_requested.connect(lambda: quits.append(1))
o3.event.emit("heard", "hi"); o3.event.emit("end", ""); app.processEvents()
r["standalone_never_auto_shows_or_hides"] = not o3.isVisible() and o3.state == "idle"
p3.command.emit("close", {}); r["standalone_close_quits"] = quits == [1]

# ---- the console protocol between page and Python ----
c = ov.parse_console_command
r["console_command"] = c('@@nova-cmd {"name": "size", "h": 300}') == ("size", {"h": "300"})
r["console_ignores_other_logs"] = c("hello") is None and c("@@nova-cmd {broken") is None and c('@@nova-cmd {"h": 1}') is None
r["console_rejects_non_string_name"] = c('@@nova-cmd {"name": 5}') is None and c('@@nova-cmd [1,2]') is None
print(json.dumps(r))
