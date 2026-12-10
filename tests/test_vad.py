import hashlib
import io

import numpy as np
import pytest

from core import vad as V
from core.questions import is_question
from core.transcribe import ListenService, TranscriptBuffer, capture_cmd, denoise_filter, RATE
from core.vad import EnergyVad, VadSegmenter

rng = np.random.default_rng(7)


def pcm(x):
    return (np.clip(x, -1, 1) * 32767).astype("<i2").tobytes()


def silence(s):
    return np.zeros(int(s * RATE))


def noise(s, a=0.15):
    return rng.normal(0, a, int(s * RATE))


def voice(sec):
    """Harmonic source through three formants with a syllable rhythm: voice-like, not a pure tone."""
    n = int(sec * RATE); t = np.arange(n) / RATE
    src = (np.mod(np.cumsum((120 + 15 * np.sin(2 * np.pi * 3 * t)) / RATE), 1.0) < 0.05).astype(float) - 0.05

    def formant(x, f, bw):
        r = np.exp(-np.pi * bw / RATE); a1, a2 = -2 * r * np.cos(2 * np.pi * f / RATE), r * r
        y = np.zeros_like(x)
        for i in range(2, len(x)):
            y[i] = x[i] - a1 * y[i - 1] - a2 * y[i - 2]
        return y
    y = sum(g * formant(src, f, b) for f, b, g in [(700, 110, 1), (1200, 120, .6), (2600, 160, .3)])
    y = y * (0.5 + 0.5 * np.sin(2 * np.pi * 4 * t)) ** 0.5
    return y / np.abs(y).max() * 0.4


class ScriptedVad:
    """Returns a scripted probability per frame, so the state machine is tested exactly."""
    def __init__(self, probs): self.p = list(probs)
    def prob(self, frame): return self.p.pop(0) if self.p else 0.0


def frames(n):
    return b"\x00\x00" * (V.WIN * n)


def test_onset_needs_150ms_of_speech():
    # 4 voiced frames = 128 ms < 150 ms: never opens a segment
    s = VadSegmenter(ScriptedVad([0.9] * 4 + [0.0] * 40))
    assert list(s.feed(frames(44))) == []
    # 5 voiced frames = 160 ms: opens, and the segment is emitted after the end silence
    s = VadSegmenter(ScriptedVad([0.9] * 20 + [0.0] * 40), min_speech=0.4)
    out = list(s.feed(frames(60)))
    assert len(out) == 1 and len(out[0]) // 2 // V.WIN >= 20


def test_preroll_keeps_the_first_word():
    s = VadSegmenter(ScriptedVad([0.0] * 20 + [0.9] * 20 + [0.0] * 40), preroll=0.3)
    out = list(s.feed(frames(80)))
    assert len(out) == 1 and len(out[0]) // 2 // V.WIN >= 20 + 9      # speech + ~0.3 s before the onset was detected


def test_hysteresis_survives_short_dips_but_ends_on_a_real_pause():
    dip = [0.9] * 15 + [0.1] * 5 + [0.9] * 15            # a 160 ms dip inside a sentence does not split it
    s = VadSegmenter(ScriptedVad(dip + [0.0] * 40))
    assert len(list(s.feed(frames(75)))) == 1


def test_long_speech_is_cut_and_continues_without_a_new_onset():
    s = VadSegmenter(ScriptedVad([0.9] * 400), max_s=5)
    out = list(s.feed(frames(400)))
    assert len(out) >= 2 and all(len(o) // 2 / RATE <= 5.1 for o in out)


@pytest.mark.parametrize("make", [EnergyVad, lambda: V.make_vad()[0]])
def test_noise_is_never_a_segment_and_voice_is(make):
    for sig in (noise(5), 0.3 * np.sin(2 * np.pi * 440 * np.arange(5 * RATE) / RATE), 0.2 * np.sin(2 * np.pi * 100 * np.arange(5 * RATE) / RATE), silence(3)):
        assert list(VadSegmenter(make()).feed(pcm(sig))) == []
    out = list(VadSegmenter(make()).feed(pcm(np.concatenate([noise(2, .02), voice(3) + noise(3, .02), noise(2, .02)]))))
    assert len(out) == 1


def test_make_vad_falls_back_without_a_model(tmp_path):
    vad, name = V.make_vad(tmp_path / "missing.onnx")
    assert name == "energy" and isinstance(vad, EnergyVad)
    bad = tmp_path / "bad.onnx"; bad.write_bytes(b"not a model")
    assert V.make_vad(bad)[1] == "energy"                              # corrupt model never breaks listening


def test_fetch_model_checks_the_hash(tmp_path, monkeypatch):
    monkeypatch.setattr(V, "model_path", lambda: tmp_path / "m" / "silero_vad.onnx")

    class R(io.BytesIO):
        def __enter__(self): return self
        def __exit__(self, *a): return False
    with pytest.raises(ValueError):
        V.fetch_model(opener=lambda *a, **k: R(b"tampered"))
    assert not (tmp_path / "m" / "silero_vad.onnx").exists()
    good = b"model-bytes"
    monkeypatch.setattr(V, "MODEL_SHA256", hashlib.sha256(good).hexdigest())
    assert V.fetch_model(opener=lambda *a, **k: R(good)).read_bytes() == good


def test_denoise_only_on_the_microphone(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))                          # no RNNoise model installed here: the FFT filter is the fallback
    assert "-af" not in capture_cmd("sink.monitor")
    cmd = capture_cmd("mic", denoise=True)
    assert cmd[cmd.index("-af") + 1].startswith("highpass=") and "afftdn" in cmd[cmd.index("-af") + 1]
    model = tmp_path / "rnnoise.rnnn"; model.write_bytes(b"x")
    assert f"arnndn=m={model}" in denoise_filter(model)                 # neural suppression when its model is installed


def test_listen_service_denoises_mic_but_not_system_sound():
    seen = {}

    class P:
        stdout = io.BytesIO(b"")
        def poll(self): return 0
        def terminate(self): pass

    def popen(cmd, **k):
        seen[cmd[cmd.index("-i") + 1]] = "-af" in cmd
        return P()
    svc = ListenService(lambda: object(), lambda: {"mic": "MIC", "monitor": "SINK.monitor"}, TranscriptBuffer(), popen=popen,
                        segmenter_factory=lambda: VadSegmenter(ScriptedVad([])))
    svc.start(them=True, me=True); svc.stop()
    assert seen == {"SINK.monitor": False, "MIC": True}


@pytest.mark.parametrize("text,expected", [
    ("What is your notice period?", True), ("can you walk me through your last project", True), ("Tell me about yourself", True),
    ("Why?", False), ("Thanks, that makes sense.", False), ("I think the budget is fine", False),
    ("So how would you scale this service", True), ("Is it okay?", True), ("", False)])
def test_is_question(text, expected):
    assert is_question(text) is expected


def test_buffer_flags_questions_from_the_other_side_only_and_notifies_listeners():
    b, seen = TranscriptBuffer(), []
    b.subscribe(seen.append)
    b.add("Them", "Hello and welcome."); b.add("Them", "What tools do you use?"); b.add("Me", "Is this fine?"); b.add("Them", "  ")
    assert [ln["question"] for ln in b.lines()] == [False, True, False]
    assert [(s["speaker"], s["question"]) for s in seen] == [("Them", False), ("Them", True), ("Me", False)]
