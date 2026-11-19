import threading

import pytest

from core import answers
from core.ai import AiError, system_prompt
from core.answers import AnswerPrefs, AutoAnswer, validate_prefs
from core.db import Database
from core.settings import Settings
from core.transcribe import TranscriptBuffer


# ---- prompt and settings
def test_the_prompt_asks_for_short_professional_speakable_answers():
    brief, detailed = system_prompt("brief"), system_prompt("detailed")
    assert "professional" in brief and "interviews" in brief and "first person" in brief
    assert "'What it means: '" not in brief and "'What it means: '" in detailed
    assert system_prompt("nonsense") == brief                      # an unknown style falls back to brief


def test_answer_prefs_are_validated_merged_and_saved():
    prefs = AnswerPrefs(Settings(Database(":memory:")))
    assert prefs.get() == answers.DEFAULT_PREFS and prefs.get()["speed"] == "instant" and prefs.get()["length"] == "brief"
    assert prefs.set({"fontSize": 22, "auto": False})["fontSize"] == 22
    assert prefs.get() == {**answers.DEFAULT_PREFS, "fontSize": 22, "auto": False}      # saved, other values kept
    for bad in ({"speed": "warp"}, {"length": "huge"}, {"fontSize": 5}, {"fontSize": 99}, {"fontSize": True}, {"auto": "yes"}, "x"):
        with pytest.raises(AiError):
            prefs.set(bad)
    assert validate_prefs({"unknown": 1}) == answers.DEFAULT_PREFS      # unknown keys are dropped


def test_corrupt_saved_prefs_fall_back_to_defaults():
    settings = Settings(Database(":memory:"))
    settings.set("answer_prefs", "{not json")
    assert AnswerPrefs(settings).get() == answers.DEFAULT_PREFS


# ---- automatic answering
class FakeTimer:
    """Collects timers so a test decides when they fire."""
    made = []

    def __init__(self, wait, fn, args=()):
        self.wait, self.fn, self.args, self.cancelled, self.daemon = wait, fn, args, False, False
        FakeTimer.made.append(self)

    def start(self): pass
    def cancel(self): self.cancelled = True

    @classmethod
    def fire_latest(cls):
        t = [x for x in cls.made if not x.cancelled][-1]
        t.cancelled = True
        t.fn(*t.args)


class FakeAi:
    def __init__(self): self.sent, self.busy = [], False
    def current(self): return {"jobId": 1, "question": "x"} if self.busy else None
    def send(self, text, use_transcript=False):
        self.sent.append((text, use_transcript))
        return 1


@pytest.fixture
def rig():
    FakeTimer.made = []
    buffer, ai = TranscriptBuffer(), FakeAi()
    state = {"listening": True, "now": 100.0}
    prefs = AnswerPrefs(Settings(Database(":memory:")))
    AutoAnswer(prefs, buffer, ai, lambda: state["listening"], timer=FakeTimer, clock=lambda: state["now"])
    return buffer, ai, prefs, state


def test_a_question_from_them_is_answered_at_once_with_the_transcript(rig):
    buffer, ai, _, _ = rig
    buffer.add("Them", "How would you scale this service?")
    assert FakeTimer.made[-1].wait == 0.0                         # "instant" is the default
    FakeTimer.fire_latest()
    assert ai.sent == [("How would you scale this service?", True)]


def test_my_own_lines_statements_and_fragments_are_never_answered(rig):
    buffer, ai, _, _ = rig
    buffer.add("Me", "How would you scale this service?")
    buffer.add("Them", "Welcome to the interview today.")
    buffer.add("Them", "Why Python?")
    assert FakeTimer.made == [] and ai.sent == []


def test_speed_setting_sets_the_wait_and_more_speech_restarts_it(rig):
    buffer, ai, prefs, _ = rig
    prefs.set({"speed": "normal"})
    buffer.add("Them", "What is WhatsApp?")
    first = FakeTimer.made[-1]
    buffer.add("Them", "We are off the API.")                    # the question came in two pieces
    assert first.cancelled and FakeTimer.made[-1].wait == answers.DELAYS["normal"]
    FakeTimer.fire_latest()
    assert ai.sent == [("What is WhatsApp?", True)]               # still the question that was asked


def test_nothing_is_answered_when_switched_off_or_not_listening(rig):
    buffer, ai, prefs, state = rig
    prefs.set({"auto": False})
    buffer.add("Them", "What tools do you use daily?")
    FakeTimer.fire_latest()
    state.update(listening=False)
    prefs.set({"auto": True})
    buffer.add("Them", "And how big was the team?")
    FakeTimer.fire_latest()
    assert ai.sent == []


def test_it_waits_for_the_previous_answer_and_drops_questions_that_went_stale(rig):
    buffer, ai, _, state = rig
    ai.busy = True
    buffer.add("Them", "What tools do you use daily?")
    FakeTimer.fire_latest()
    assert ai.sent == [] and FakeTimer.made[-1].wait == answers.RETRY_S      # tries again shortly
    ai.busy = False
    FakeTimer.fire_latest()
    assert len(ai.sent) == 1
    ai.busy = True
    buffer.add("Them", "And how big was the team?")
    state["now"] += answers.STALE_S + 1
    FakeTimer.fire_latest()
    ai.busy = False
    assert len(ai.sent) == 1 and not [t for t in FakeTimer.made if not t.cancelled]


def test_a_failing_provider_does_not_break_listening(rig):
    buffer, ai, _, _ = rig
    ai.send = lambda text, use_transcript=False: (_ for _ in ()).throw(AiError("auth", "Add an API key first"))
    buffer.add("Them", "How would you scale this service?")
    FakeTimer.fire_latest()                                       # logs and carries on


def test_real_timers_answer_in_the_background():
    buffer, ai = TranscriptBuffer(), FakeAi()
    done = threading.Event()
    ai.send = lambda text, use_transcript=False: done.set()
    AutoAnswer(AnswerPrefs(Settings(Database(":memory:"))), buffer, ai, lambda: True)
    buffer.add("Them", "How would you scale this service?")
    assert done.wait(2)


def test_a_timer_that_was_replaced_while_firing_does_not_answer_early(rig):
    buffer, ai, prefs, _ = rig
    prefs.set({"speed": "normal"})
    buffer.add("Them", "What is WhatsApp?")
    old = FakeTimer.made[-1]
    buffer.add("Them", "We are off the API.")                    # replaces the timer
    old.fn(*old.args)                                             # the replaced timer still runs (it was already firing)
    assert ai.sent == []                                          # ... and is ignored: the wait is not skipped
    FakeTimer.fire_latest()
    assert len(ai.sent) == 1


def test_a_typed_question_that_wins_the_race_makes_the_auto_answer_wait_not_vanish(rig):
    from core.ai import BUSY
    buffer, ai, _, _ = rig
    attempts = []

    def send(text, use_transcript=False):
        attempts.append(text)
        if len(attempts) == 1:
            raise AiError("bad", BUSY)                            # someone typed a question a moment earlier
        return 1
    ai.send = send
    buffer.add("Them", "How would you scale this service?")
    FakeTimer.fire_latest()                                       # busy: kept and retried shortly
    assert FakeTimer.made[-1].wait == answers.RETRY_S
    FakeTimer.fire_latest()
    assert attempts == ["How would you scale this service?"] * 2
