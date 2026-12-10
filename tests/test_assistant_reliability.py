"""Listening and answering reliability, each case taken from a real failure in assistant.log:
  - a sentence cut off after a 0.6 s pause ("Okay Nova, can you...", a lone "Open.")
  - a wake phrase the spotter heard at score 0.99 but that was thrown away because it was not among the first words
  - the model's malformed tool call spoken aloud as {"presskeys": "alt+f4"}
  - a one-off provider 500 turning a request into a web search"""
from types import SimpleNamespace

import pytest

from assistant.agent import Agent, parse_step
from assistant.core import Assistant
from assistant.listener import VAD_END_SILENCE_AWAKE_S, VAD_END_SILENCE_S, VoiceLoop, end_silence_for
from assistant.wake import strip_wake
from core.ai import AiError

RATE = 16000
PCM = b"\x00\x01" * 1600


# ---------- how long a pause ends a sentence ----------
def test_nova_waits_longer_for_a_command_than_for_the_wake_phrase():
    assert end_silence_for(awake=False) == VAD_END_SILENCE_S
    assert end_silence_for(awake=True) == VAD_END_SILENCE_AWAKE_S
    assert VAD_END_SILENCE_AWAKE_S > VAD_END_SILENCE_S >= 0.7        # 0.6 s cut "Okay Nova, can you..." in half


# ---------- the wake phrase, once the spotter has already confirmed it ----------
@pytest.mark.parametrize("text,command", [("so um hey nova what time is it", "what time is it"), ("yeah okay then hey Nova open chrome", "open chrome"),
                                          ("hey nova", ""), ("right so Noah, volume thirty", "volume thirty")])
def test_a_confirmed_wake_phrase_is_found_anywhere_in_the_speech(text, command):
    assert strip_wake(text, anywhere=True) == command


def test_the_wake_phrase_is_the_greeting_plus_name_even_if_the_name_came_up_earlier():
    assert strip_wake("Nova is great, hey Nova what time is it", anywhere=True) == "what time is it"
    assert strip_wake("hey nova open the nova app", anywhere=True) == "open the nova app"


@pytest.mark.parametrize("text", ["I know a novel idea", "what is happening now", "the weather was lovely", ""])
def test_anywhere_still_needs_her_name(text):
    assert strip_wake(text, anywhere=True) is None


def test_without_the_spotter_the_name_must_still_open_the_sentence():
    assert strip_wake("so um hey nova what time is it") is None            # unchanged: Whisper alone is a weaker gate


class Stt:
    def __init__(self, *heard):
        self.heard, self.confidence = list(heard), None

    def transcribe(self, pcm):
        text, self.confidence = self.heard.pop(0)
        return text


class Kws:
    last_score = 0.99

    def find(self, pcm):
        return 0


class Spy:
    def __getattr__(self, name):
        return lambda *a: SimpleNamespace(ok=True, say=name)


def make(*heard, kws=None, expecting=None, refine=None, trust=None, brain=None):
    events, spoken, clock = [], [], [0.0]
    loop = VoiceLoop(brain or Assistant(Spy()), Stt(*heard), say=spoken.append, clock=lambda: clock[0], emit=lambda k, t: events.append((k, t)),
                     greeter=lambda mid: "Hello.", kws=kws, expecting=expecting, refine=refine, trust=trust)
    loop.clock = clock
    return loop, events, spoken


def test_speech_before_the_wake_phrase_no_longer_loses_the_request():
    loop, events, _ = make(("so I was saying hey Nova what time is it", -0.2), kws=Kws())
    loop.on_segment(PCM, 0.0)
    assert ("heard", "what time is it") in events


def test_without_a_spotter_that_same_speech_is_still_ignored():
    loop, events, _ = make(("so I was saying hey Nova what time is it", -0.2))
    loop.on_segment(PCM, 0.0)
    assert not any(k == "heard" for k, _ in events)


# ---------- a command cut off after its verb ----------
def test_a_lone_verb_asks_what_instead_of_guessing():
    loop, events, spoken = make(("Open.", -0.2))
    loop.wake_now()
    loop.on_segment(PCM, 0.0)
    assert spoken == ["Open what?"] and not any(k == "heard" for k, _ in events)


def test_the_next_words_finish_the_cut_off_command():
    loop, events, _ = make(("Open.", -0.2), ("WhatsApp.", -0.2))
    loop.wake_now()
    loop.on_segment(PCM, 0.0)
    loop.on_segment(PCM, 1.0)
    assert ("heard", "open WhatsApp.") in events


def test_a_whole_new_request_replaces_the_dangling_verb():
    loop, events, _ = make(("Open.", -0.2), ("what time is it", -0.2))
    loop.wake_now()
    loop.on_segment(PCM, 0.0)
    loop.on_segment(PCM, 1.0)
    assert ("heard", "what time is it") in events and ("heard", "open what time is it") not in events and loop._dangling is None


@pytest.mark.parametrize("reply", ["No.", "Nothing.", "Yeah.", "Hmm.", "Never mind"])
def test_an_unrelated_reply_to_open_what_cancels_instead_of_running_a_bogus_command(reply):
    loop, events, spoken = make(("Open.", -0.2), (reply, -0.2))
    loop.wake_now()
    loop.on_segment(PCM, 0.0)
    loop.on_segment(PCM, 1.0)
    assert not any(k == "heard" for k, _ in events) and loop._dangling is None and spoken == ["Open what?"]


def test_the_dangling_verb_expires_with_the_follow_up_window():
    loop, events, _ = make(("Open.", -0.2), ("WhatsApp.", -0.2))
    loop.wake_now()
    loop.on_segment(PCM, 0.0)
    loop.clock[0] = 60.0                                   # long after the window closed
    loop.on_segment(PCM, 60.0)
    assert ("heard", "open WhatsApp.") not in events


def test_ending_the_conversation_forgets_the_dangling_verb():
    loop, _, _ = make(("Open.", -0.2))
    loop.wake_now()
    loop.on_segment(PCM, 0.0)
    assert loop._dangling is not None
    loop._end()
    assert loop._dangling is None and not loop._dangling_active()


def test_the_dangling_window_starts_after_nova_has_finished_asking():
    loop, _, _ = make(("Open.", -0.2))
    loop.wake_now()

    def slow_say(text):
        loop.clock[0] += 4.0                               # speaking takes four seconds
    loop._say = slow_say
    loop.on_segment(PCM, 0.0)
    from assistant.listener import RECENT_EXCHANGE_S
    assert loop._dangling[1] == pytest.approx(loop.clock[0] + RECENT_EXCHANGE_S)


def test_a_one_word_answer_to_her_own_question_is_not_taken_for_a_cut_off_verb():
    loop, events, spoken = make(("Read.", -0.2), expecting=lambda: True)
    loop.wake_now()
    loop.on_segment(PCM, 0.0)
    assert ("heard", "Read.") in events and "Read what?" not in spoken


# ---------- the model's malformed replies are never spoken ----------
@pytest.mark.parametrize("text", ['{"presskeys": "alt+f4"}', '{"unknown": 1}', '{"tool": 5}', '{\n  "presskeys": "alt+f4"\n}', '{\n"tool": "x"'])
def test_json_that_is_neither_a_tool_call_nor_an_answer_is_invalid_not_speech(text):
    assert parse_step(text)[0] == "invalid"


@pytest.mark.parametrize("text,kind", [("It is Tokyo.", "say"), ('{"say": "Done."}', "say"), ('{"tool": "disk_usage", "args": {}}', "tool")])
def test_real_answers_and_tool_calls_are_unchanged(text, kind):
    assert parse_step(text)[0] == kind


@pytest.mark.parametrize("name,canonical", [("press_keys", "press_keys"), ("presskeys", "press_keys"), ("Press-Keys", "press_keys"), ("pressKeys", "press_keys")])
def test_tool_names_are_matched_loosely(name, canonical):
    from assistant.tools import canonical_tool_name
    assert canonical_tool_name(name) == canonical


def test_an_unknown_tool_name_is_left_alone():
    from assistant.tools import canonical_tool_name
    assert canonical_tool_name("fly_to_the_moon") == "fly_to_the_moon"


class Script:
    def __init__(self, *replies):
        self.replies, self.seen = list(replies), []

    def complete(self, messages):
        self.seen.append([m["content"] for m in messages])
        return self.replies.pop(0)


def test_the_agent_asks_the_model_to_fix_a_malformed_reply_and_never_speaks_it():
    tb = SimpleNamespace(catalogue=lambda: "")
    ai = Script('{"presskeys": "alt+f4"}', '{"say": "Okay, closed it."}')
    out = Agent(ai, tb).run("close the window")
    assert out.say == "Okay, closed it." and "presskeys" not in out.say
    assert "ONE JSON object" in ai.seen[1][-1]


def test_the_agent_gives_up_gracefully_if_the_model_keeps_replying_in_a_broken_format():
    tb = SimpleNamespace(catalogue=lambda: "")
    out = Agent(Script(*(['{"presskeys": "x"}'] * 6)), tb).run("close the window")
    assert "presskeys" not in out.say and out.say


# ---------- a one-off provider error is retried ----------
class FakeSecrets:
    def has(self, k):
        return True

    def get(self, k):
        return "sk-test"


CFG = {"provider": "groq", "models": {"groq": "m"}, "customBase": "", "fallback": False, "stt": {}}


def test_a_single_server_error_is_retried_once():
    from assistant.llm import Answerer
    calls = []

    def stream(base, key, model, messages):
        calls.append(1)
        if len(calls) == 1:
            raise AiError("server", "The provider had a problem (500).")
        yield '{"say": "Paris."}'

    a = Answerer(lambda: dict(CFG), FakeSecrets(), stream=stream, sleep=lambda s: None)
    assert a.complete([{"role": "user", "content": "capital of france"}]) == '{"say": "Paris."}' and len(calls) == 2


def test_a_wrong_key_is_never_retried():
    from assistant.llm import Answerer
    calls = []

    def stream(base, key, model, messages):
        calls.append(1)
        raise AiError("auth", "bad key")
        yield ""

    a = Answerer(lambda: dict(CFG), FakeSecrets(), stream=stream, sleep=lambda s: None)
    with pytest.raises(AiError):
        a.complete([{"role": "user", "content": "hi"}])
    assert len(calls) == 1


def test_a_provider_that_keeps_failing_stops_after_the_retry():
    from assistant.llm import Answerer
    calls = []

    def stream(base, key, model, messages):
        calls.append(1)
        raise AiError("server", "down")
        yield ""

    a = Answerer(lambda: dict(CFG), FakeSecrets(), stream=stream, sleep=lambda s: None)
    with pytest.raises(AiError):
        a.complete([{"role": "user", "content": "hi"}])
    assert len(calls) == 2


# ---------- what the log keeps ----------
def test_a_missed_wake_phrase_logs_only_the_start_of_what_was_heard(caplog):
    import logging
    loop, _, _ = make(("the weather was lovely today and I was thinking about the long road home from the coast", -0.3), kws=Kws())
    with caplog.at_level(logging.INFO, logger="nova.assistant"):
        loop.on_segment(PCM, 0.0)
    text = " ".join(r.getMessage() for r in caplog.records)
    assert "the weather was lovely" in text and "long road home" not in text


# ---------- once woken she stays open until she is told to close ----------
def test_nothing_closes_the_conversation_by_itself():
    loop, events, _ = make(("Hey Nova what time is it", -0.2))
    loop.on_segment(PCM, 0.0)
    loop.clock[0] = 10 ** 6
    loop.tick()
    assert loop.awake and not any(k == "end" for k, _ in events)


def test_a_request_long_after_the_last_answer_needs_no_wake_phrase():
    loop, events, _ = make(("Hey Nova what time is it", -0.2), ("what is the date", -0.2))
    loop.on_segment(PCM, 0.0)
    loop.clock[0] = 3 * 3600.0
    loop.on_segment(PCM, 3 * 3600.0)
    assert ("heard", "what is the date") in events


def test_a_plain_statement_of_what_to_do_is_answered_too_when_it_was_clearly_heard():
    loop, events, _ = make(("Hey Nova what time is it", -0.2), ("the weather in Pune", -0.2))
    loop.on_segment(PCM, 0.0)
    loop.on_segment(PCM, 1.0)
    assert ("heard", "the weather in Pune") in events


def test_nova_plus_the_task_works_while_she_is_open():
    loop, events, _ = make(("Hey Nova what time is it", -0.2), ("Nova, find a pizza place nearby", -0.2))
    loop.on_segment(PCM, 0.0)
    loop.on_segment(PCM, 1.0)
    assert ("heard", "find a pizza place nearby") in events


def test_she_does_as_many_tasks_in_a_row_as_she_is_given():
    asks = ["what time is it", "Nova open chrome", "the weather in Pune", "what is the date", "Nova volume thirty", "and play some music"]
    loop, events, _ = make(("Hey Nova hello there", -0.2), *[(a, -0.2) for a in asks])
    for i in range(len(asks) + 1):
        loop.on_segment(PCM, float(i))
    assert sum(1 for k, _ in events if k == "heard") == len(asks) and loop.awake and not any(k == "end" for k, _ in events)


@pytest.mark.parametrize("phrase", ["Nova close", "close yourself", "Nova, close yourself", "close nova", "hey nova goodbye", "that's all", "go away", "Nova, you can go"])
def test_an_explicit_close_closes_her(phrase):
    loop, events, _ = make(("Hey Nova what time is it", -0.2), (phrase, -0.2))
    loop.on_segment(PCM, 0.0)
    loop.on_segment(PCM, 1.0)
    assert ("end", "explicit") in events and not loop.awake


@pytest.mark.parametrize("phrase", ["thanks", "thank you Nova", "never mind", "Nova, nothing", "cancel"])
def test_thanks_and_never_mind_do_not_close_her(phrase):
    loop, events, _ = make(("Hey Nova what time is it", -0.2), (phrase, -0.2))
    loop.on_segment(PCM, 0.0)
    loop.on_segment(PCM, 1.0)
    assert ("end", "explicit") not in events and loop.awake


def test_closing_after_silence_can_still_be_asked_for_with_the_environment(monkeypatch):
    from assistant import listener
    monkeypatch.setenv("NOVA_IDLE_CLOSE_S", "45")
    assert listener._idle_close_s() == 45.0
    for bad in ("", "abc", "0", "-5"):
        monkeypatch.setenv("NOVA_IDLE_CLOSE_S", bad)
        assert listener._idle_close_s() is None
    monkeypatch.delenv("NOVA_IDLE_CLOSE_S")
    assert listener._idle_close_s() is None


def test_the_same_garbled_speech_is_asked_about_when_it_follows_straight_after_her_answer():
    from assistant.listener import SORRY
    loop, events, spoken = make(("Hey Nova what time is it", -0.2), ("what is the", -1.4))
    loop.on_segment(PCM, 0.0)
    spoken.clear()
    loop.on_segment(PCM, 1.0)
    assert spoken == [SORRY]


def test_garbled_speech_that_starts_with_her_name_is_always_asked_about():
    from assistant.listener import SORRY
    loop, events, spoken = make(("Hey Nova what time is it", -0.2), ("Nova is that a little branch", -1.4))
    loop.on_segment(PCM, 0.0)
    loop.clock[0] = 3600.0
    spoken.clear()
    loop.on_segment(PCM, 3600.0)
    assert spoken == [SORRY]


@pytest.mark.parametrize("remark", ["his age", "and in Hindi please", "Pudgen's net worth"])
def test_a_clearly_heard_follow_up_right_after_an_answer_is_the_next_question(remark):
    loop, events, _ = make(("Hey Nova what is the capital of France", -0.2), (remark, -0.2))
    loop.on_segment(PCM, 0.0)
    loop.on_segment(PCM, 1.0)
    assert ("heard", remark) in events


def test_the_reply_to_her_greeting_is_a_request_too():
    loop, events, _ = make(("Hey Nova", -0.1), ("my calendar tomorrow", -0.2))
    loop.on_segment(PCM, 0.0)
    loop.on_segment(PCM, 1.0)
    assert ("heard", "my calendar tomorrow") in events


def test_the_first_words_after_the_shortcut_are_a_request_too():
    loop, events, _ = make(("my calendar tomorrow", -0.2))
    loop.wake_now()                                          # a conversation opened by the shortcut: nothing has been said yet
    loop.on_segment(PCM, 0.0)
    assert ("heard", "my calendar tomorrow") in events


# ---------- closing: never while she is working; at once when the user closes or stops her ----------
def test_a_stop_word_after_cutting_her_off_closes_the_conversation_outright():
    loop, events, _ = make(("Nova stop", -0.2))
    loop.wake_now()
    loop.interrupt()
    loop.on_segment(PCM, 0.0)
    assert ("end", "explicit") in events and not any(k == "heard" for k, _ in events) and not loop.awake


@pytest.mark.parametrize("phrase", ["hey nova close", "hey nova that's all", "hey nova goodbye"])
def test_saying_close_or_goodbye_is_an_explicit_close(phrase):
    loop, events, _ = make((phrase, -0.2))
    loop.on_segment(PCM, 0.0)
    assert ("end", "explicit") in events


def test_closing_the_window_also_ends_the_conversation_behind_it():
    loop, events, _ = make(("hey nova what time is it", -0.2), ("and the date please", -0.2))
    loop.on_segment(PCM, 0.0)
    loop.close_conversation()
    loop.on_segment(PCM, 1.0)                              # said inside what used to be the follow-up window
    assert not loop.awake and sum(1 for k, _ in events if k == "heard") == 1


def test_an_answer_that_finishes_after_the_user_closed_the_window_is_dropped():
    holder = {}

    class SlowBrain:
        def handle(self, text):
            holder["loop"].close_conversation()             # the user pressed Esc while Nova was still working on it
            return SimpleNamespace(ok=True, say="late answer")

    loop, events, spoken = make(("hey nova what time is it", -0.2), brain=SlowBrain())
    holder["loop"] = loop
    loop.on_segment(PCM, 0.0)
    assert spoken == [] and not any(k == "reply" for k, _ in events)


def test_a_new_request_after_a_close_is_answered_normally():
    loop, events, spoken = make(("hey nova what time is it", -0.2), ("hey nova what is the date", -0.2))
    loop.on_segment(PCM, 0.0)
    loop.close_conversation()
    loop.clock[0] = 5.0
    loop.on_segment(PCM, 5.0)
    assert [t for k, t in events if k == "heard"] == ["what time is it", "what is the date"]


# ---------- the accurate model: warmed early, waited for, and given the second look ----------
class Refine:
    """Stands in for BackgroundStt: not loaded until warm()/wait_loaded() has run, and then it hears what it was told to."""

    def __init__(self, text, confidence=-0.2, loaded=False, wait_result=True):
        self.text, self.confidence, self.loaded, self.warmed, self.waited, self.calls, self.wait_result = text, confidence, loaded, 0, 0, 0, wait_result

    def warm(self):
        self.warmed += 1

    def wait_loaded(self, timeout):
        self.waited += 1
        self.loaded = self.wait_result
        return self.wait_result

    def transcribe(self, pcm):
        self.calls += 1
        return self.text if self.loaded else ""


def test_the_accurate_model_starts_loading_the_moment_nova_is_called():
    refine = Refine("Hello Nova.")
    loop, _, _ = make(("hello nova", -0.2), kws=Kws(), refine=refine)
    loop.on_segment(PCM, 0.0)
    assert refine.warmed >= 1


def test_the_shortcut_also_warms_the_accurate_model():
    refine = Refine("x")
    loop, _, _ = make(refine=refine)
    loop.wake_now()
    assert refine.warmed >= 1


def test_a_doubtful_request_waits_for_the_accurate_model_instead_of_acting_on_garbage():
    refine = Refine("Hey Nova, what is the capital of France?")
    loop, events, _ = make(("Hey Nova, is that a little branch", -1.36), refine=refine)
    loop.on_segment(PCM, 0.0)
    assert refine.waited == 1 and ("heard", "what is the capital of france") in events


def test_a_confident_request_does_not_wait_for_the_accurate_model():
    refine = Refine("never used")
    loop, events, _ = make(("Hey Nova, what time is it", -0.1), refine=refine)
    loop.on_segment(PCM, 0.0)
    assert refine.waited == 0 and ("heard", "what time is it") in events


def test_a_wake_phrase_the_quick_model_missed_is_confirmed_by_the_accurate_one():
    refine = Refine("Hello Nova.", loaded=True)
    loop, events, _ = make(("Hello.", -0.2), kws=Kws(), refine=refine)
    loop.on_segment(PCM, 0.0)
    assert ("greet", "Hello.") in events


def test_a_wake_phrase_both_models_miss_is_still_ignored():
    refine = Refine("Hello.", loaded=True)
    loop, events, _ = make(("Hello.", -0.2), kws=Kws(), refine=refine)
    loop.on_segment(PCM, 0.0)
    assert not any(k == "greet" for k, _ in events)


def test_a_doubtful_follow_up_gets_a_second_look_before_it_is_thrown_away():
    refine = Refine("What is the capital of France?", loaded=True)
    loop, events, _ = make(("Hey Nova what time is it", -0.1), ("capital of France", -1.0), refine=refine)
    loop.on_segment(PCM, 0.0)
    loop.on_segment(PCM, 1.0)
    assert ("heard", "what is the capital of france?") in events or ("heard", "What is the capital of France?") in events


def test_a_transcript_nobody_can_make_sense_of_asks_to_repeat_instead_of_guessing():
    loop, events, spoken = make(("Hey Nova, is that a little branch", -1.4))
    loop.on_segment(PCM, 0.0)
    assert spoken == ["Sorry, I didn't catch that. Could you say it again?"] and not any(k == "heard" for k, _ in events)
    assert loop.awake                                        # still listening for the repeat


def test_a_command_the_rules_understand_is_never_second_guessed_by_the_score():
    loop, events, _ = make(("Hey Nova, open chrome", -1.4), trust=lambda c: True)
    loop.on_segment(PCM, 0.0)
    assert ("heard", "open chrome") in events


def test_the_accurate_model_loads_on_demand_and_can_be_waited_for():
    import time
    from assistant.stt import BackgroundStt

    class Model:
        def __init__(self, name, names=()):
            time.sleep(0.05)
            self.confidence = -0.3

        def transcribe(self, pcm):
            return "ok"

    stt = BackgroundStt("m", loader=Model, lazy=True, idle_s=0)
    assert not stt.loaded
    assert stt.wait_loaded(5) is True and stt.loaded
    assert stt.transcribe(b"") == "ok" and stt.confidence == -0.3


def test_warming_an_already_loaded_model_changes_nothing_and_a_failed_load_is_not_waited_on_forever():
    from assistant.stt import BackgroundStt

    class Broken:
        def __init__(self, name, names=()):
            raise RuntimeError("out of memory")

    stt = BackgroundStt("m", loader=Broken, lazy=True, idle_s=0)
    stt.warm()
    assert stt.wait_loaded(5) is False and stt.error


# ---------- a close is final: nothing she was in the middle of brings the window back ----------
def after_close(events, mark):
    return [k for k, _ in events[mark:] if k in ("heard", "reply", "greet", "listening", "error")]


def test_pressing_esc_while_the_accurate_model_is_still_loading_does_not_revive_the_chat():
    holder, marks = {}, {}

    class ClosingRefine(Refine):
        def wait_loaded(self, timeout):
            marks["at"] = len(holder["events"])
            holder["loop"].close_conversation()              # Esc during the wait
            return True

    refine = ClosingRefine("Hey Nova, what is the capital of France?")
    loop, events, spoken = make(("Hey Nova, is that a little branch", -1.36), refine=refine)
    holder.update(loop=loop, events=events)
    loop.on_segment(PCM, 0.0)
    assert after_close(events, marks["at"]) == [] and spoken == [] and not loop.awake


def test_pressing_esc_while_she_is_speaking_an_answer_does_not_reopen_the_window():
    loop, events, _ = make(("hey nova what time is it", -0.1))
    mark = {}

    def say(text):
        mark["at"] = len(events)
        loop.close_conversation()                            # Esc while she talks: speech stops, say() returns
    loop._say = say
    loop.on_segment(PCM, 0.0)
    assert after_close(events, mark["at"]) == [] and not loop.awake


def test_pressing_esc_while_she_is_greeting_does_not_reopen_the_window():
    loop, events, _ = make(("hello nova", -0.1))
    mark = {}

    def say(text):
        mark["at"] = len(events)
        loop.close_conversation()
    loop._say = say
    loop.on_segment(PCM, 0.0)
    assert after_close(events, mark["at"]) == [] and not loop.awake


def test_pressing_esc_while_she_asks_to_repeat_does_not_reopen_the_window():
    loop, events, _ = make(("Hey Nova, is that a little branch", -1.4))
    mark = {}

    def say(text):
        mark["at"] = len(events)
        loop.close_conversation()
    loop._say = say
    loop.on_segment(PCM, 0.0)
    assert after_close(events, mark["at"]) == [] and not loop.awake


# ---------- "I didn't catch that" cannot loop, and never answers her own question ----------
def test_she_asks_to_repeat_at_most_twice_in_a_row():
    from assistant.listener import SORRY
    garbled = ("Hey Nova, is that a little branch", -1.4)
    loop, events, spoken = make(garbled, garbled, garbled)
    for i in range(3):
        loop.on_segment(PCM, float(i))
    assert spoken == [SORRY, SORRY] and not any(k == "heard" for k, _ in events)


def test_a_clear_request_starts_the_count_again():
    from assistant.listener import SORRY
    garbled = ("Hey Nova, is that a little branch", -1.4)
    loop, events, spoken = make(garbled, garbled, ("Hey Nova, what time is it", -0.1), garbled)
    for i in range(4):
        loop.on_segment(PCM, float(i))
    assert spoken.count(SORRY) == 3 and ("heard", "what time is it") in events


def test_a_one_word_answer_to_her_own_question_is_never_asked_to_repeat():
    loop, events, spoken = make(("Hey Nova, yes", -1.4), expecting=lambda: True)
    loop.on_segment(PCM, 0.0)
    assert "Sorry, I didn't catch that. Could you say it again?" not in spoken and ("heard", "yes") in events


# ---------- the second look is bounded ----------
def test_a_model_that_could_not_be_loaded_is_not_asked_to_transcribe():
    refine = Refine("never", wait_result=False)
    loop, events, _ = make(("Hey Nova, is that a little branch", -0.9), refine=refine)
    loop.on_segment(PCM, 0.0)
    assert refine.waited == 1 and refine.calls == 0 and ("heard", "is that a little branch") in events


def test_a_stale_confidence_is_never_reused_by_the_accurate_model():
    from assistant.stt import BackgroundStt

    class Model:
        confidence = -0.3

        def __init__(self, name, names=()):
            pass

        def transcribe(self, pcm):
            return "ok"

    stt = BackgroundStt("m", loader=Model, lazy=True, idle_s=0)
    assert stt.wait_loaded(5) and stt.transcribe(b"") == "ok" and stt.confidence == -0.3
    stt._stt = None                                          # unloaded while idle
    assert stt.transcribe(b"") == "" and stt.confidence is None


# ---------- after a long quiet spell: questions, commands and "Nova, ..." always work; a loose remark needs her name (it may be the TV) ----------
@pytest.mark.parametrize("ask", ["what is the capital of France", "open spotify", "How old is he?", "capital of France?"])
def test_a_question_or_command_hours_later_is_always_answered(ask):
    loop, events, _ = make(("Hey Nova what time is it", -0.2), (ask, -0.2))
    loop.on_segment(PCM, 0.0)
    loop.clock[0] = 5 * 3600.0
    loop.on_segment(PCM, 5 * 3600.0)
    assert any(k == "heard" for k, _ in events[len(events) - 4:]) and sum(1 for k, _ in events if k == "heard") == 2


def test_the_same_remark_with_her_name_is_answered_after_a_long_quiet_spell():
    loop, events, _ = make(("Hey Nova what time is it", -0.2), ("Nova, the weather in Pune", -0.2))
    loop.on_segment(PCM, 0.0)
    loop.clock[0] = 3600.0
    loop.on_segment(PCM, 3600.0)
    assert ("heard", "the weather in pune") in events


# ---------- a command she understands is a command, whatever its wording or length, whenever she is open ----------
@pytest.mark.parametrize("command", ["Sleep.", "sleep", "put it to sleep", "put the laptop to sleep", "go to sleep", "suspend", "hibernate", "lock the screen",
                                     "mute", "what's my battery"])
def test_a_command_the_rules_know_is_done_even_hours_later_and_even_in_one_word(command):
    loop, events, _ = make(("Hey Nova what time is it", -0.2), (command, -0.3))
    loop.on_segment(PCM, 0.0)
    loop.clock[0] = 5 * 3600.0
    loop.on_segment(PCM, 5 * 3600.0)
    assert ("heard", command) in events


def test_a_command_the_rules_know_is_done_even_when_the_transcript_was_doubtful():
    loop, events, _ = make(("Hey Nova what time is it", -0.2), ("put it to sleep", -1.0))
    loop.on_segment(PCM, 0.0)
    loop.on_segment(PCM, 1.0)
    assert ("heard", "put it to sleep") in events


# ---------- the wake phrase found by the accurate model is judged by ITS score, not the quick model's score for the garbage it heard ----------
def test_a_wake_phrase_the_accurate_model_is_sure_of_is_accepted_whatever_the_quick_model_made_of_it():
    refine = Refine("Hey Nova.", confidence=-0.1, loaded=True)
    loop, events, _ = make(("I am not a fan of the video.", -2.06), kws=Kws(), refine=refine)
    loop.on_segment(PCM, 0.0)
    assert ("greet", "Hello.") in events


def test_a_wake_phrase_the_accurate_model_is_unsure_of_is_still_refused():
    refine = Refine("Hey Nova.", confidence=-2.0, loaded=True)
    loop, events, _ = make(("I am not a fan of the video.", -2.06), kws=Kws(), refine=refine)
    loop.on_segment(PCM, 0.0)
    assert not any(k == "greet" for k, _ in events)


# ---------- the log says what was dropped, so a dropped request can be diagnosed ----------
# ---------- while she is open, nothing the user says is filtered out as noise ----------
@pytest.mark.parametrize("said", ["the weather in Pune", "I am going to take a shower", "weather", "so yeah that was funny", "Pudgen"])
def test_whatever_is_said_while_she_is_open_is_taken_as_input_even_hours_later(said):
    loop, events, _ = make(("Hey Nova what time is it", -0.2), (said, -0.2))
    loop.on_segment(PCM, 0.0)
    loop.clock[0] = 5 * 3600.0
    loop.on_segment(PCM, 5 * 3600.0)
    assert ("heard", said) in events


def test_a_doubtful_transcript_is_still_taken_as_input_not_dropped_as_noise():
    loop, events, _ = make(("Hey Nova what time is it", -0.2), ("his age", -1.0))
    loop.on_segment(PCM, 0.0)
    loop.clock[0] = 3600.0
    loop.on_segment(PCM, 3600.0)
    assert ("heard", "his age") in events


@pytest.mark.parametrize("filler", ["uh", "Okay.", "hmm", "um"])
def test_a_lone_filler_sound_is_still_not_input(filler):
    loop, events, _ = make(("Hey Nova what time is it", -0.2), (filler, -0.2))
    loop.on_segment(PCM, 0.0)
    loop.on_segment(PCM, 1.0)
    assert sum(1 for k, _ in events if k == "heard") == 1


def test_garbled_input_is_asked_about_even_after_a_long_pause_never_silently_dropped():
    from assistant.listener import SORRY
    loop, events, spoken = make(("Hey Nova what time is it", -0.2), ("what is the", -1.4))
    loop.on_segment(PCM, 0.0)
    loop.clock[0] = 3600.0
    spoken.clear()
    loop.on_segment(PCM, 3600.0)
    assert spoken == [SORRY]


# ---------- speech over her is input, not something to discard ----------
def test_something_said_over_her_while_she_is_open_is_taken_as_the_next_input():
    loop, _, _ = make(("Hey Nova what time is it", -0.2))
    loop.on_segment(PCM, 0.0)
    assert loop.takes_over(PCM) is True                      # no transcription needed: everything said to an open Nova is for her


def test_speech_over_a_reminder_when_she_is_not_open_still_needs_her_name():
    loop, _, _ = make(("Nova stop", -0.2), ("hello there", -0.2))
    assert loop.takes_over(PCM) is True
    assert loop.takes_over(PCM) is False


# ---------- the microphone filter can be switched off ----------
@pytest.mark.parametrize("value,expected", [(None, True), ("1", True), ("0", False), ("off", False), ("false", False), ("no", False), (" OFF ", False)])
def test_the_microphone_noise_filter_can_be_turned_off(value, expected):
    from assistant.mic import denoise_enabled
    assert denoise_enabled({} if value is None else {"NOVA_MIC_DENOISE": value}) is expected


def test_every_doubtful_input_gets_the_accurate_models_opinion_with_no_cap():
    refine = Refine("", loaded=True)
    loop, events, _ = make(("Hey Nova what time is it", -0.1), ("capital of France", -1.0), ("room noise again", -1.0), refine=refine)
    for i in range(3):
        loop.on_segment(PCM, float(i))
    assert refine.calls == 2 and sum(1 for k, _ in events if k == "heard") == 3     # and none of them is dropped for being doubtful
