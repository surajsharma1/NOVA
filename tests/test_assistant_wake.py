from types import SimpleNamespace

from assistant.core import Assistant
from assistant import listener
from assistant.listener import VoiceLoop

PCM = b"\x00\x01" * 1600


class Spy:
    def __init__(self):
        self.did = []

    def __getattr__(self, name):
        return lambda *a: (self.did.append((name, a)) or SimpleNamespace(ok=True, say=name))


class Stt:
    def __init__(self, *lines):
        self.lines = list(lines)

    def transcribe(self, pcm):
        return self.lines.pop(0)


def make(*lines, stop=None):
    said, events, clock, spy = [], [], [0.0], Spy()
    loop = VoiceLoop(Assistant(spy), Stt(*lines), say=said.append, clock=lambda: clock[0], emit=lambda k, t: events.append((k, t)),
                     stop_speech=stop or (lambda: None), greeter=lambda mid: "Hello. What can I do for you?")
    return loop, spy, said, events, clock


def test_the_shortcut_opens_a_conversation_without_the_wake_words_or_a_greeting():
    loop, _, said, events, _ = make()
    assert not loop.awake
    loop.wake_now()
    assert loop.awake and events == [("listening", "")] and said == []


def test_a_request_right_after_the_shortcut_needs_no_hey_nova():
    loop, spy, _, events, clock = make("what time is it")
    loop.wake_now()
    clock[0] = 1.0
    loop.on_segment(PCM, started=0.5)
    assert spy.did and [k for k, _ in events] == ["listening", "working", "heard", "reply", "listening"]


def test_the_window_never_closes_by_itself_however_long_nobody_speaks():
    loop, _, _, events, clock = make()
    loop.wake_now()
    clock[0] = 7 * 24 * 3600.0                      # a week of silence
    loop.tick()
    assert loop.awake and ("end", "") not in events


def test_closing_after_silence_is_an_opt_in(monkeypatch):
    monkeypatch.setattr(listener, "IDLE_CLOSE_S", 30.0)
    loop, _, _, events, clock = make()
    loop.wake_now()
    clock[0] = 29.0
    loop.tick()
    assert loop.awake and ("end", "") not in events
    clock[0] = 31.0
    loop.tick()
    assert not loop.awake and events[-1] == ("end", "")


def test_pressing_the_shortcut_while_nova_is_talking_silences_her_first():
    stopped = []
    loop, _, _, _, _ = make(stop=lambda: stopped.append(1))
    loop._speaking_since = 0.0                      # mid-sentence
    loop.wake_now()
    assert stopped == [1] and loop.awake


def test_without_the_shortcut_speech_without_hey_nova_is_still_ignored():
    loop, spy, _, events, _ = make("what time is it")
    loop.on_segment(PCM)
    assert spy.did == [] and [k for k, _ in events] == ["ignored"]
