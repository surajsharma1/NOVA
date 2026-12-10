import numpy as np
import pytest

from assistant import voiceprint as vp

PCM = lambda seconds: b"\x01\x00" * int(16000 * seconds)


class FakeEmbed:
    """Maps a clip to a vector by its first sample, so tests choose who is 'speaking'."""
    VOICES = {1: [1.0, 0.0], 2: [0.9, 0.1], 3: [0.0, 1.0]}

    def __call__(self, pcm):
        return vp._unit(self.VOICES[int.from_bytes(pcm[:2], "little")])


def clip(who, seconds=2.0):
    return who.to_bytes(2, "little") * int(16000 * seconds)


def test_enrol_needs_real_speech():
    with pytest.raises(ValueError):
        vp.enrol(FakeEmbed(), [clip(1, 0.5), clip(1, 0.5)])


def test_gate_accepts_the_owner_and_rejects_others():
    owner, scores = vp.enrol(FakeEmbed(), [clip(1), clip(2)])
    gate = vp.VoiceGate(FakeEmbed(), owner, limit=0.5)
    assert min(scores) > 0.9 and gate.is_owner(clip(1)) and not gate.is_owner(clip(3))


def test_unreadable_audio_is_not_the_owner():
    def boom(pcm):
        raise RuntimeError("bad")
    assert not vp.VoiceGate(boom, np.ones(2), limit=0.5).is_owner(clip(1))


def test_print_roundtrip_and_forget(tmp_path):
    path = tmp_path / "p.npy"
    assert not vp.enrolled(path)
    vp.save(np.array([1.0, 0.0], dtype=np.float32), path)
    assert vp.enrolled(path)
    vp.forget(path)
    assert not vp.enrolled(path)


def test_gate_is_off_unless_wanted_and_enrolled(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    assert vp.VoiceGate.load(False) is None and vp.VoiceGate.load(True) is None


def test_voice_loop_ignores_a_stranger_but_trusts_short_follow_ups():
    from assistant.listener import VoiceLoop
    seen = []

    class Gate:
        last_score = 0.1
        def is_owner(self, pcm): return False

    loop = VoiceLoop(brain=lambda t: seen.append(t), stt=None, voice=Gate())
    assert loop._is_owner(clip(3, 3.0), was_awake=False) is False
    assert loop._is_owner(clip(3, 3.0), was_awake=True) is False
    assert loop._is_owner(clip(3, 0.4), was_awake=True) is True
    assert VoiceLoop(brain=None, stt=None)._is_owner(clip(3), False) is True
