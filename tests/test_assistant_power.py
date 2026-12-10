"""Power / resource behaviour of the voice pipeline: the big model loads on demand and is released when idle, Whisper threads are capped,
and while nobody has called Nova no Whisper work is done unless the cheap wake detector hears "Hey Nova"."""
import threading

import pytest

from assistant import stt
from assistant.listener import VoiceLoop


class FakeModel:
    def __init__(self, model, names=()):
        self.model_name, self.calls = model, 0

    def transcribe(self, pcm):
        self.calls += 1
        return "hello"


def _wait(stt_obj, timeout=2.0):
    assert stt_obj.ready.wait(timeout)


def test_lazy_model_is_not_loaded_until_first_use():
    loads = []
    big = stt.BackgroundStt("big", loader=lambda m, names=(): loads.append(m) or FakeModel(m), lazy=True)
    assert loads == [] and not big.ready.is_set()
    assert big.transcribe(b"\0\0") == ""          # first call: loads in the background, caller falls back to the quick transcript
    _wait(big)
    assert loads == ["big"] and big.transcribe(b"\0\0") == "hello"


def test_model_is_released_after_idle_and_reloaded_on_next_use():
    now, loads = [0.0], []
    big = stt.BackgroundStt("big", loader=lambda m, names=(): loads.append(m) or FakeModel(m), lazy=True, idle_s=60, clock=lambda: now[0])
    big.transcribe(b"\0\0")
    _wait(big)
    now[0] = 30
    assert big.unload_if_idle() is False and big.loaded
    now[0] = 100
    assert big.unload_if_idle() is True and not big.loaded
    assert big.transcribe(b"\0\0") == ""
    _wait(big)
    assert loads == ["big", "big"] and big.loaded


def test_failed_load_keeps_listening_working():
    def boom(model, names=()):
        raise RuntimeError("no disk")
    big = stt.BackgroundStt("big", loader=boom, lazy=True)
    assert big.transcribe(b"\0\0") == ""
    _wait(big)
    assert big.error == "no disk" and not big.loaded


def test_whisper_threads_are_capped_and_overridable(monkeypatch):
    monkeypatch.delenv("NOVA_STT_THREADS", raising=False)
    monkeypatch.setattr(stt.os, "cpu_count", lambda: 32)
    assert stt._threads() == 8
    monkeypatch.setattr(stt.os, "cpu_count", lambda: 2)
    assert stt._threads() == 2
    monkeypatch.setenv("NOVA_STT_THREADS", "6")
    assert stt._threads() == 6


class CountingStt:
    def __init__(self, text):
        self.text, self.calls, self.lens = text, 0, []

    def try_transcribe(self, pcm):
        self.calls += 1
        self.lens.append(len(pcm))
        return self.text

    transcribe = try_transcribe


class Spotter:
    def __init__(self, start):
        self.start, self.seen = start, 0

    def find(self, pcm):
        self.seen += 1
        return self.start


def _loop(text, start, awake=False):
    got, whisper = [], CountingStt(text)
    loop = VoiceLoop(object(), whisper, clock=lambda: 0.0, emit=lambda k, t: None, early=got.append, kws=Spotter(start))
    if awake:
        loop._awake_until = 100.0
    return loop, whisper, got


def test_partial_costs_no_whisper_when_the_detector_hears_no_wake_phrase():
    loop, whisper, got = _loop("Hey Nova open firefox", start=None)
    loop.on_partial(b"\0\0" * 16000)
    assert whisper.calls == 0 and got == []


def test_partial_runs_whisper_only_from_the_spotted_phrase():
    loop, whisper, got = _loop("Hey Nova open firefox", start=4000)
    loop.on_partial(b"\0\0" * 16000)
    assert whisper.calls == 1 and whisper.lens == [(16000 - 4000) * 2] and got == ["open firefox"]


def test_partial_in_a_conversation_does_not_need_the_detector():
    loop, whisper, got = _loop("open firefox", start=None, awake=True)
    loop.on_partial(b"\0\0" * 16000)
    assert whisper.calls == 1 and got == ["open firefox"]


def test_failed_load_is_not_retried_on_every_request_but_after_a_backoff():
    now, attempts = [0.0], []

    def boom(model, names=()):
        attempts.append(1)
        raise RuntimeError("offline")
    big = stt.BackgroundStt("big", loader=boom, lazy=True, clock=lambda: now[0])
    big.transcribe(b"\0\0")
    _wait(big)
    for _ in range(5):
        big.transcribe(b"\0\0")                    # inside the backoff: no new attempt
    assert len(attempts) == 1
    now[0] = stt.LOAD_RETRY_S + 1
    big.transcribe(b"\0\0")
    _wait(big)
    assert len(attempts) == 2


def test_model_is_not_released_while_a_decode_is_running():
    now, started, release = [0.0], threading.Event(), threading.Event()

    class Slow(FakeModel):
        def transcribe(self, pcm):
            started.set()
            release.wait(2)
            return "slow"
    big = stt.BackgroundStt("big", loader=lambda m, names=(): Slow(m), lazy=True, idle_s=60, clock=lambda: now[0])
    big.transcribe(b"\0\0")
    _wait(big)
    t = threading.Thread(target=big.transcribe, args=(b"\0\0",))
    t.start()
    assert started.wait(2)
    now[0] = 500                                   # far past idle_s, but a decode is in flight
    assert big.unload_if_idle() is False
    release.set()
    t.join(2)
    now[0] = 500 + 30
    assert big.unload_if_idle() is False           # just used: the idle clock restarted when the decode ended
    now[0] = 500 + 100
    assert big.unload_if_idle() is True
