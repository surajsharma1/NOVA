"""On-demand listening: the microphone opens when asked and is let go afterwards, so background speech can never start Nova."""
import types

import pytest

from assistant import listen_mode as lm
from assistant.listener import VoiceLoop


def test_on_demand_is_the_default():
    assert lm.listen_mode(env={}, saved_always=False) == lm.MANUAL


def test_the_tray_choice_turns_always_listening_on():
    assert lm.listen_mode(env={}, saved_always=True) == lm.ALWAYS


@pytest.mark.parametrize("env,saved,expected", [({"NOVA_LISTEN": "manual"}, True, "manual"), ({"NOVA_LISTEN": "ALWAYS"}, False, "always"), ({"NOVA_LISTEN": "junk"}, True, "always")])
def test_the_environment_beats_the_saved_choice(env, saved, expected):
    assert lm.listen_mode(env=env, saved_always=saved) == expected


def test_idle_close_defaults_per_mode_and_can_be_overridden():
    assert lm.idle_close_s(lm.MANUAL, env={}) == lm.MANUAL_IDLE_CLOSE_S
    assert lm.idle_close_s(lm.ALWAYS, env={}) == lm.ALWAYS_IDLE_CLOSE_S == 120.0      # two minutes of silence closes her in either mode
    assert lm.idle_close_s(lm.ALWAYS, env={"NOVA_IDLE_CLOSE_S": "12"}) == 12.0
    assert lm.idle_close_s(lm.MANUAL, env={"NOVA_IDLE_CLOSE_S": "nope"}) == lm.MANUAL_IDLE_CLOSE_S


def _loop(clock, idle_close):
    ended = []
    loop = VoiceLoop(types.SimpleNamespace(handle=lambda t: None), types.SimpleNamespace(transcribe=lambda p: ""), clock=clock, emit=lambda k, t: ended.append(k), idle_close=idle_close)
    return loop, ended


def test_a_conversation_closes_after_the_silence_timeout():
    now = [100.0]
    loop, events = _loop(lambda: now[0], lambda: 30.0)
    loop.wake_now()
    now[0] += 29
    loop.tick()
    assert "end" not in events
    now[0] += 2
    loop.tick()
    assert "end" in events


def test_without_a_timeout_the_conversation_stays_open():
    now = [100.0]
    loop, events = _loop(lambda: now[0], lambda: None)
    loop.wake_now()
    now[0] += 100000
    loop.tick()
    assert "end" not in events


class FakeVoice:
    def __init__(self, busy=False):
        self.busy, self.stopped = busy, False

    def stop(self):
        self.stopped = True


def _service(always, voice):
    from assistant.service import AssistantService
    import threading
    svc = AssistantService.__new__(AssistantService)
    svc._always, svc._voice, svc._lock, svc._release_gen, svc._active_at = always, voice, threading.Lock(), 0, 0.0
    return svc


@pytest.fixture(autouse=True)
def released(monkeypatch):
    """release_models is recorded (and runs inline) instead of freeing real models."""
    from assistant import service
    calls = []
    monkeypatch.setattr(service, "release_models", lambda: calls.append("released"))
    monkeypatch.setattr(service.threading, "Thread", lambda target, **k: types.SimpleNamespace(start=target))
    return calls


def test_the_microphone_is_released_when_a_conversation_ends_in_on_demand_mode():
    voice = FakeVoice()
    svc = _service(False, voice)
    svc._try_release()
    assert voice.stopped and svc._voice is None


def test_the_microphone_stays_open_in_always_mode_but_the_heavy_models_are_released(released):
    voice = FakeVoice()
    svc = _service(True, voice)
    svc._try_release()
    assert not voice.stopped and svc._voice is voice          # the wake-word detector keeps listening…
    assert released == ["released"]                           # …and nothing else stays loaded


def test_models_are_released_when_an_on_demand_conversation_ends_too(released):
    svc = _service(False, FakeVoice())
    svc._try_release()
    assert released == ["released"]


def test_a_new_call_cancels_a_release_that_was_waiting(released, monkeypatch):
    from assistant import service
    svc = _service(True, FakeVoice(busy=True))
    pending = []
    monkeypatch.setattr(service.QTimer, "singleShot", lambda ms, fn: pending.append(fn))
    svc._try_release()                                        # still speaking: it will look again in a second
    svc._on_event("listening", "")                            # …but she was called again meanwhile
    pending[0]()
    assert released == []


def test_the_microphone_is_not_released_while_she_is_still_speaking(monkeypatch):
    from assistant import service
    voice = FakeVoice(busy=True)
    svc = _service(False, voice)
    waited = []
    monkeypatch.setattr(service.QTimer, "singleShot", lambda ms, fn: waited.append(ms))
    svc._try_release()
    assert not voice.stopped and waited == [service.RELEASE_RETRY_MS]


def _reaper(monkeypatch, loaded=True, awake=False, busy=False, quiet_for=100.0):
    from assistant import service
    import time as _time
    svc = _service(True, types.SimpleNamespace(busy=busy, _loop=types.SimpleNamespace(awake=awake)))
    monkeypatch.setattr(service, "models_loaded", lambda: loaded)
    monkeypatch.setattr(service.time, "monotonic", lambda: 1000.0)
    svc._active_at = 1000.0 - quiet_for
    return svc


def test_models_loaded_by_a_false_wake_up_are_freed_once_it_has_been_quiet(released, monkeypatch):
    _reaper(monkeypatch)._reap()
    assert released == ["released"]


def test_nothing_is_freed_while_she_is_in_a_conversation_or_it_was_not_quiet_yet(released, monkeypatch):
    _reaper(monkeypatch, awake=True)._reap()
    _reaper(monkeypatch, busy=True)._reap()
    _reaper(monkeypatch, quiet_for=5.0)._reap()
    _reaper(monkeypatch, loaded=False)._reap()
    assert released == []


def test_models_loaded_only_by_a_voice_preview_are_freed_even_with_no_microphone_open(released, monkeypatch):
    from assistant import service
    svc = _service(False, None)                               # no voice thread at all: she is not listening
    monkeypatch.setattr(service, "models_loaded", lambda: True)
    monkeypatch.setattr(service.time, "monotonic", lambda: 1000.0)
    svc._active_at = 1000.0 - 5
    svc._reap()
    assert released == []                                     # the preview only just played
    svc.note_activity()
    svc._active_at -= 100
    svc._reap()
    assert released == ["released"]
