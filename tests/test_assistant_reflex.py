from types import SimpleNamespace

import pytest

from assistant.core import Assistant
from assistant.reflex import plan_clauses, split_clauses


class Spy:
    def __init__(self):
        self.did = []

    def knows_app(self, app):
        return True

    def __getattr__(self, name):
        return lambda *a: (self.did.append((name, a)) or SimpleNamespace(ok=True, say=name))


@pytest.mark.parametrize("text,clauses", [
    ("open firefox and turn the volume down", ["open firefox", "turn the volume down"]),
    ("open firefox, then close chrome", ["open firefox", "close chrome"]),
    ("mute. open spotify", ["mute", "open spotify"]),
    ("open firefox and then take a screenshot", ["open firefox", "take a screenshot"]),
    ("play salt and pepper", ["play salt and pepper"]),            # "and" only splits before a command verb
    ("play rock and roll", ["play rock and roll"]),
    ("open terminal and run ls", ["open terminal and run ls"]),
    ("", []),
    ("   ", []),
])
def test_split_clauses(text, clauses):
    assert split_clauses(text) == clauses


def test_plan_runs_only_simple_reversible_clauses():
    names = [i.name for i in plan_clauses("open firefox and turn the volume down")]
    assert names == ["open_app", "volume_change"]
    assert plan_clauses("open firefox") is None                       # one clause: the normal path handles it
    assert plan_clauses("open firefox and search for cats") is None   # a clause that takes free text is not for the fast path
    assert plan_clauses("shut down and open firefox") is None         # power actions always take the confirmation path
    assert plan_clauses("open firefox and blah blah") is None         # every clause must be understood
    assert plan_clauses("open terminal and run ls") is None


def test_assistant_runs_each_clause_in_order_and_joins_the_replies():
    spy = Spy()
    r = Assistant(spy).handle("open firefox and turn the volume down")
    assert spy.did == [("open_app", ("firefox",)), ("volume_change", (-10,))]
    assert r.ok and r.say == "open_app. volume_change"


def test_a_failing_clause_does_not_stop_the_rest_and_is_reported():
    class Flaky(Spy):
        def open_app(self, app):
            self.did.append(("open_app", (app,)))
            return SimpleNamespace(ok=False, say=f"I couldn't find an app called {app}")

    spy = Flaky()
    r = Assistant(spy).handle("open nothing and mute")
    assert [d[0] for d in spy.did] == ["open_app", "volume_mute"]
    assert not r.ok and "couldn't find" in r.say and r.say.endswith("volume_mute")


def test_unsafe_compounds_fall_back_to_the_normal_path():
    spy = Spy()
    Assistant(spy).handle("shut down and open firefox")
    assert ("shutdown", ()) not in spy.did                             # never fired without a spoken yes


def test_a_pending_confirmation_is_not_hijacked_by_the_fast_path():
    spy, clock = Spy(), [0.0]
    brain = Assistant(spy, clock=lambda: clock[0])
    assert "confirm" in brain.handle("shut down").say.lower()
    brain.handle("yes and mute")                                       # still the answer to the question, not two commands
    assert ("shutdown", ()) in spy.did


# ---------- streaming: act on a clause while the sentence is still being spoken ----------
def test_early_fire_waits_for_a_stable_or_finished_clause():
    spy = Spy()
    brain = Assistant(spy)
    brain.early("open fire")                                   # half a word, first look: nothing
    assert spy.did == []
    brain.early("open firefox")                                # a single clause, seen once: could still grow ("open firefox for ...")
    assert spy.did == []
    brain.early("open firefox")                                # same words twice in a row: stable
    assert spy.did == [("open_app", ("firefox",))]
    brain.early("open firefox")                                # never twice
    assert len(spy.did) == 1


def test_a_clause_followed_by_another_is_finished_and_fires_at_once():
    spy = Spy()
    brain = Assistant(spy)
    brain.early("open firefox and turn")
    assert spy.did == [("open_app", ("firefox",))]


def test_the_final_pass_does_not_repeat_what_already_ran():
    spy = Spy()
    brain = Assistant(spy)
    brain.early("open firefox and turn")
    r = brain.handle("open firefox and turn the volume down")
    assert spy.did == [("open_app", ("firefox",)), ("volume_change", (-10,))]
    assert r.say == "open_app. volume_change"
    spy.did.clear()
    brain.handle("open firefox")                               # a new sentence starts clean
    assert spy.did == [("open_app", ("firefox",))]


def test_early_fire_when_everything_was_already_done_just_confirms():
    spy = Spy()
    brain = Assistant(spy)
    brain.early("open firefox and turn")
    brain.early("open firefox and turn")
    r = brain.handle("open firefox")
    assert [d[0] for d in spy.did] == ["open_app"] and r.say == "open_app"


def test_early_fire_only_launches_apps_that_exist_and_never_risky_things():
    class NoApps(Spy):
        def knows_app(self, app):
            return False

    spy = NoApps()
    brain = Assistant(spy)
    for _ in range(2):
        brain.early("open nonexistent")
        brain.early("shut down and open")
        brain.early("mute and close firefox")
    assert spy.did == []


def test_early_does_nothing_while_a_question_is_pending():
    spy = Spy()
    brain = Assistant(spy)
    brain.handle("shut down")
    brain.early("open firefox and turn")
    assert spy.did == []


# ---------- dictation: the place is not the text ----------
@pytest.mark.parametrize("said,payload,place", [
    ("type hello world", "hello world", ""),
    ("type, I just built an app.", "I just built an app", ""),
    ("type in notepad. I just built an app", "I just built an app", "notepad"),
    ("type in the word hello", "the word hello", ""),             # "word" is also a word: no pause after it, so it stays text
    ("type in Word, hello", "hello", "Word"),
    ("write this down, the demo is Thursday", "the demo is Thursday", ""),
    ("type on my way", "on my way", ""),
])
def test_type_target_splits_place_from_text(said, payload, place):
    from assistant.reflex import type_target
    assert type_target(said) == (payload, place)


@pytest.mark.parametrize("said", ["open firefox", "typeset this", "what type of laptop is this", "type"])
def test_type_target_is_none_when_it_is_not_dictation(said):
    from assistant.reflex import type_target
    assert type_target(said) is None


def test_dictation_with_a_place_goes_to_that_app():
    calls = []

    class Tools:
        def has(self, name):
            return True

        def call(self, name, args):
            calls.append((name, args))
            return SimpleNamespace(ok=True, spoken="typed", text="")

    Assistant(Spy(), tools=Tools()).handle("type in notepad. I just built an app")
    assert calls == [("type_text", {"text": "I just built an app", "enter": False, "app": "notepad"})]


# ---------- the voice loop hands partial transcripts to the brain ----------
def _loop(stt_text, awake=False):
    from assistant.listener import VoiceLoop
    got = []

    class Stt:
        def transcribe(self, pcm):
            return stt_text

    clock = [0.0]
    loop = VoiceLoop(Spy(), Stt(), clock=lambda: clock[0], emit=lambda k, t: None, early=got.append)
    if awake:
        loop._awake_until = 100.0
    return loop, got


def test_partial_with_the_wake_phrase_goes_to_early():
    loop, got = _loop("Hey Nova, open firefox and turn")
    loop.on_partial(b"\x00\x00" * 16000)
    assert got == ["open firefox and turn"]


def test_partial_without_the_wake_phrase_is_ignored_unless_in_a_conversation():
    loop, got = _loop("open firefox and turn")
    loop.on_partial(b"\x00\x00" * 16000)
    assert got == []
    loop, got = _loop("open firefox and turn", awake=True)
    loop.on_partial(b"\x00\x00" * 16000)
    assert got == ["open firefox and turn"]
    loop, got = _loop("I am going to open the window", awake=True)    # side-talk is not a request
    loop.on_partial(b"\x00\x00" * 16000)
    assert got == []


# ---------- review fixes ----------
def test_early_launch_is_not_fired_from_inside_a_note_or_reminder():
    spy = Spy()
    brain = Assistant(spy)
    for text in ("remind me to call mom and open firefox", "type buy milk and open kate", "remember to open firefox and open kate"):
        brain.early(text)
        brain.early(text)
    assert spy.did == []


def test_a_cancelled_early_start_does_not_colour_the_next_command():
    spy = Spy()
    brain = Assistant(spy)
    brain.early("open firefox and turn")
    brain.early_cancel()                                       # the sentence was dropped (no wake phrase on the final pass)
    spy.did.clear()
    assert brain.handle("mute").say == "volume_mute"           # not "open_app. volume_mute"


class SlowStt:
    """Models the real thing: one decode at a time; a partial must never wait behind the final."""
    def __init__(self, text="Hey Nova, open firefox and turn"):
        import threading
        self.text, self.lock, self.started = text, threading.Lock(), []

    def transcribe(self, pcm):
        with self.lock:
            return self.text

    def try_transcribe(self, pcm):
        if not self.lock.acquire(blocking=False):
            return None
        try:
            return self.text
        finally:
            self.lock.release()


def _loop_with(stt, got):
    from assistant.listener import VoiceLoop
    return VoiceLoop(Spy(), stt, clock=lambda: 0.0, emit=lambda k, t: None, early=got.append)


def test_a_partial_skips_instead_of_waiting_when_the_model_is_busy():
    got, stt = [], SlowStt()
    loop = _loop_with(stt, got)
    stt.lock.acquire()                                         # the final segment is being decoded
    loop.on_partial(b"\x00\x00" * 16000)
    stt.lock.release()
    assert got == []


def test_a_partial_from_an_earlier_sentence_is_dropped():
    got, stt = [], SlowStt()
    loop = _loop_with(stt, got)
    token = loop.seq
    loop.on_segment(b"\x00\x00" * 16000)                       # the final pass for that sentence has started: the sequence moves on
    loop.on_partial(b"\x00\x00" * 16000, token)
    assert got == []
    loop.on_partial(b"\x00\x00" * 16000, loop.seq)             # a fresh one is fine
    assert got == ["open firefox and turn"]


def test_the_loop_cancels_early_state_when_a_sentence_is_ignored():
    from assistant.listener import VoiceLoop
    cancelled = []
    loop = VoiceLoop(Spy(), SlowStt("just some chatter"), clock=lambda: 0.0, emit=lambda k, t: None, early_cancel=lambda: cancelled.append(1))
    loop.on_segment(b"\x00\x00" * 16000)
    assert cancelled == [1]


@pytest.mark.parametrize("phrase", ["tell me how to do a backup", "what is the best time to do laundry", "how do I do a to do list", "show task manager",
                                    "where is Paris", "where is the Eiffel tower", "where are my keys", "where did I save the report", "write down hello world"])
def test_ordinary_requests_are_not_stolen_by_the_new_rules(phrase):
    from assistant.intents import parse
    assert parse(phrase).name not in ("list_tasks", "where_is", "recall", "remember", "add_task", "agenda")


def test_the_real_ui_phrases_still_work():
    from assistant.intents import parse
    assert parse("where is the save button").name == "where_is" and parse("where's the file menu").name == "where_is"
    assert parse("where is the save on the screen").name == "where_is"
    assert parse("what's on my to do list").name == "list_tasks" and parse("show my tasks").name == "list_tasks"
