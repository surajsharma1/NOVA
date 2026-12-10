"""Hearing: visible progress while Nova works, no more skipping of long speech, and a Siri-style two-threshold wake gate."""
from types import SimpleNamespace

from assistant.core import Assistant
from assistant.listener import (SECOND_CHANCE_S, WAKE_CONFIDENT_LOGPROB, WAKE_MIN_LOGPROB, WAKE_PEEK_S, VoiceLoop)

PCM = b"\x00\x01" * 1600
RATE = 16000


class Spy:
    def __getattr__(self, name):
        return lambda *a: SimpleNamespace(ok=True, say=name)


class Stt:
    """Answers with queued (text, confidence) pairs and remembers how many seconds of audio each call was given."""

    def __init__(self, *heard):
        self.heard, self.seconds, self.confidence = list(heard), [], None

    def transcribe(self, pcm):
        self.seconds.append(len(pcm) / 2 / RATE)
        text, self.confidence = self.heard.pop(0)
        return text


class Kws:
    """Stands in for the keyword spotter: says where the wake phrase starts (a sample index), or None."""

    def __init__(self, start=None):
        self.start, self.calls = start, 0

    def find(self, pcm):
        self.calls += 1
        return self.start


def make(*heard, kws=None):
    events, clock = [], [0.0]
    stt = Stt(*heard)
    loop = VoiceLoop(Assistant(Spy()), stt, say=lambda t: None, clock=lambda: clock[0], emit=lambda k, t: events.append((k, t)),
                     greeter=lambda mid: "Hello.", kws=kws)
    return loop, stt, events, clock


def kinds(events):
    return [k for k, _ in events]


def test_working_is_shown_between_the_wake_phrase_and_the_answer():
    loop, _, events, _ = make(("Hey Nova, what time is it", -0.2))
    loop.on_segment(PCM, started=0.0)
    assert kinds(events).index("working") < kinds(events).index("heard")


def test_noise_that_is_not_for_nova_never_shows_progress():
    loop, _, events, _ = make(("the weather was lovely yesterday", -0.3))
    loop.on_segment(PCM, started=0.0)
    assert "working" not in kinds(events)


def test_a_follow_up_shows_progress_while_it_is_being_transcribed():
    loop, _, events, clock = make(("what time is it", -0.2))
    loop.wake_now()
    clock[0] = 1.0
    events.clear()
    loop.on_segment(PCM, started=0.5)
    assert kinds(events)[0] == "working"


def test_long_speech_is_peeked_at_not_skipped():
    long_pcm = b"\x00\x01" * int(RATE * 12)
    loop, stt, events, _ = make(("so then he said we should go", -0.3))
    loop.on_segment(long_pcm, started=0.0)
    assert stt.seconds == [WAKE_PEEK_S]                       # only the opening was read, and it was not for Nova
    assert "working" not in kinds(events)


def test_long_speech_that_opens_with_the_wake_phrase_is_heard_in_full():
    long_pcm = b"\x00\x01" * int(RATE * 12)
    loop, stt, events, _ = make(("Hey Nova", -0.2), ("Hey Nova what is on my screen", -0.2))
    loop.on_segment(long_pcm, started=0.0)
    assert stt.seconds == [WAKE_PEEK_S, 12.0] and "heard" in kinds(events)


def test_a_confident_wake_phrase_opens_the_conversation():
    loop, _, events, _ = make(("Hey Nova", WAKE_CONFIDENT_LOGPROB + 0.1))
    loop.on_segment(PCM, started=0.0)
    assert "greet" in kinds(events)


def test_a_doubtful_wake_phrase_waits_for_a_second_try():
    middle = (WAKE_CONFIDENT_LOGPROB + WAKE_MIN_LOGPROB) / 2
    loop, _, events, clock = make(("Hey Nova", middle), ("Hey Nova", middle))
    loop.on_segment(PCM, started=0.0)
    assert "greet" not in kinds(events) and "working" not in kinds(events)
    clock[0] = SECOND_CHANCE_S - 1
    loop.on_segment(PCM, started=clock[0])
    assert "greet" in kinds(events)


def test_a_doubtful_wake_phrase_is_forgotten_after_the_second_chance_window():
    middle = (WAKE_CONFIDENT_LOGPROB + WAKE_MIN_LOGPROB) / 2
    loop, _, events, clock = make(("Hey Nova", middle), ("Hey Nova", middle))
    loop.on_segment(PCM, started=0.0)
    clock[0] = SECOND_CHANCE_S + 1
    loop.on_segment(PCM, started=clock[0])
    assert "greet" not in kinds(events)


def test_a_wake_phrase_the_model_was_unsure_about_never_triggers():
    loop, _, events, clock = make(("Hey Nova", WAKE_MIN_LOGPROB - 0.3), ("Hey Nova", WAKE_MIN_LOGPROB - 0.3))
    loop.on_segment(PCM, started=0.0)
    clock[0] = 1.0
    loop.on_segment(PCM, started=1.0)
    assert "greet" not in kinds(events)


def test_a_model_that_reports_no_confidence_is_trusted():
    loop, _, events, _ = make(("Hey Nova", None))
    loop.on_segment(PCM, started=0.0)
    assert "greet" in kinds(events)


def test_a_call_with_a_request_is_not_held_back_by_a_low_score():
    """With words after "Hey Nova" the score is mostly about the request, which the accurate model re-reads: only a bare call is gated."""
    middle = (WAKE_CONFIDENT_LOGPROB + WAKE_MIN_LOGPROB) / 2
    loop, _, events, _ = make(("Hey Nova, open firefox", middle))
    loop.on_segment(PCM, started=0.0)
    assert "heard" in kinds(events)


# ---- pass 1: the keyword spotter ----
def test_speech_the_spotter_does_not_recognise_is_never_transcribed():
    kws = Kws(None)
    loop, stt, events, _ = make(kws=kws)
    loop.on_segment(PCM, started=0.0)
    assert kws.calls == 1 and stt.seconds == [] and kinds(events) == ["ignored"]


def test_speech_the_spotter_recognises_is_transcribed_from_just_before_the_phrase():
    long_pcm = b"\x00\x01" * int(RATE * 12)
    kws = Kws(start=int(RATE * 8))                        # the phrase starts 8 s in
    loop, stt, events, _ = make(("Hey Nova, what time is it", -0.2), kws=kws)
    loop.on_segment(long_pcm, started=0.0)
    assert stt.seconds == [4.0] and "heard" in kinds(events)      # only the last 4 s were read: no head peek, no skipped speech


def test_progress_is_shown_the_moment_the_spotter_fires():
    loop, _, events, _ = make(("Hey Nova, what time is it", -0.2), kws=Kws(0))
    loop.on_segment(PCM, started=0.0)
    assert kinds(events)[0] == "working"


def test_a_false_alarm_of_the_spotter_is_confirmed_away_by_the_speech_model():
    loop, _, events, _ = make(("the weather was lovely", -0.3), kws=Kws(0))
    loop.on_segment(PCM, started=0.0)
    assert kinds(events) == ["ignored"]                           # a false alarm never reaches the screen: nothing is shown, so nothing has to be taken down


def test_the_spotter_is_not_asked_while_a_conversation_is_open():
    kws = Kws(None)
    loop, _, events, clock = make(("what time is it", -0.2), kws=kws)
    loop.wake_now()
    clock[0] = 1.0
    loop.on_segment(PCM, started=0.5)
    assert kws.calls == 0 and "heard" in kinds(events)
