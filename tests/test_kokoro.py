import wave
from types import SimpleNamespace

import pytest

from assistant.tts import KOKORO, Speaker, kokoro_text, numbers_to_words, synthesize_kokoro, voice_dir


@pytest.mark.parametrize("text,spoken", [
    ("at 9:00 AM", "at nine AM"), ("at 12:30 PM", "at twelve thirty PM"), ("at 3:05 PM", "at three oh five PM"), ("at 17:00", "at seventeen o'clock"),
    ("2 events", "two events"), ("21 tasks", "twenty-one tasks"), ("120 files", "one hundred twenty files"), ("1,250 files", "one thousand two hundred fifty files"),
    ("3.5 GB", "three point five GB"), ("in 2026", "in twenty twenty-six"), ("in 2005", "in two thousand five"), ("40%", "forty percent"),
    ("no digits here", "no digits here"), ("0", "zero"),
])
def test_numbers_become_words_because_kokoro_skips_digits(text, spoken):
    assert numbers_to_words(text) == spoken


def test_kokoro_text_also_cleans_markdown_and_units():
    assert kokoro_text("You have **2** events at 9:00 AM") == "You have two events at nine AM"


class FakeTts:
    sample_rate = 24000

    def __init__(self): self.said = []

    def generate(self, text, sid=0, speed=1.0):
        self.said.append((text, sid))
        return SimpleNamespace(samples=[0.0, 0.5, -0.5, 1.5] * 600, sample_rate=24000)


def test_synthesize_kokoro_writes_a_clamped_16_bit_wav(tmp_path, monkeypatch):
    from core.db import Database
    monkeypatch.delenv("NOVA_VOICE_ID", raising=False)
    monkeypatch.setattr("core.db.Database", lambda *a, **k: Database(tmp_path / "empty.db"))     # not the real saved voice choice
    tts, path = FakeTts(), str(tmp_path / "a.wav")
    secs = synthesize_kokoro(tts, "At 9:00 AM", path)
    assert tts.said == [("At nine AM", 3)]          # af_heart, a female voice, by default
    with wave.open(path, "rb") as w:
        assert (w.getframerate(), w.getnchannels(), w.getsampwidth(), w.getnframes()) == (24000, 1, 2, 2400) and secs == pytest.approx(0.1)


def kokoro_dir(tmp_path):
    d = tmp_path / KOKORO
    d.mkdir()
    for f in ("model.onnx", "voices.bin", "tokens.txt"):
        (d / f).write_bytes(b"x")
    return d


def speaker(tmp_path, kokoro_loader, piper_loader=lambda p: object(), piper=True):
    if piper:
        (tmp_path / "en_US-lessac-high.onnx").write_bytes(b"x")
    return Speaker(voice_loader=piper_loader, kokoro_loader=kokoro_loader, run=lambda *a, **k: SimpleNamespace(returncode=0, stdout=""),
                   which=lambda n: f"/usr/bin/{n}", voice_path=tmp_path)


def test_kokoro_is_the_default_and_light_switches_to_piper(tmp_path, monkeypatch):
    kokoro_dir(tmp_path)
    monkeypatch.delenv("NOVA_VOICE", raising=False)
    assert speaker(tmp_path, lambda d: FakeTts()).engine == "kokoro"
    monkeypatch.setenv("NOVA_VOICE", "light")
    assert speaker(tmp_path, lambda d: pytest.fail("must not load")).engine == "piper"


def test_without_kokoro_files_piper_is_used(tmp_path):
    assert speaker(tmp_path, lambda d: pytest.fail("must not load")).engine == "piper"


def test_a_broken_kokoro_falls_back_to_piper(tmp_path, monkeypatch):
    kokoro_dir(tmp_path)
    monkeypatch.setenv("NOVA_VOICE", "kokoro")

    def boom(d):
        raise RuntimeError("bad model")

    assert speaker(tmp_path, boom).engine == "piper"


def test_voice_can_be_forced_with_the_environment(tmp_path, monkeypatch):
    kokoro_dir(tmp_path)
    monkeypatch.setenv("NOVA_VOICE", "piper")
    assert speaker(tmp_path, lambda d: pytest.fail("must not load")).engine == "piper"


def test_speaking_with_kokoro_plays_the_wav_then_cleans_up(tmp_path, monkeypatch):
    monkeypatch.setenv("NOVA_VOICE", "kokoro")
    kokoro_dir(tmp_path)
    played = []

    class Proc:
        def wait(self, timeout=None): return 0
        def terminate(self): pass

    sp = Speaker(voice_loader=lambda p: object(), kokoro_loader=lambda d: FakeTts(), run=lambda *a, **k: SimpleNamespace(returncode=0, stdout=""),
                 which=lambda n: f"/usr/bin/{n}", voice_path=tmp_path, popen=lambda argv, **k: played.append(argv) or Proc())
    sp.speak("You have 2 events")
    assert sp.engine == "kokoro" and len(played) == 1 and played[0][-1].endswith(".wav")
    import os
    assert not os.path.exists(played[0][-1])


real = pytest.mark.skipif(not (voice_dir() / KOKORO / "model.onnx").is_file(), reason="Kokoro model not installed")


@real
def test_real_kokoro_says_a_sentence_with_numbers(tmp_path):
    pytest.importorskip("sherpa_onnx")
    from assistant.tts import load_kokoro
    tts = load_kokoro(voice_dir() / KOKORO)
    secs = synthesize_kokoro(tts, "You have 2 events today, the first at 9:00 AM.", str(tmp_path / "x.wav"))
    assert 2.0 < secs < 12.0


@pytest.mark.parametrize("text,spoken", [
    ("Your IP is 192.168.1.20", "Your IP is one nine two dot one six eight dot one dot two zero"),
    ("Python 3.11.2", "Python three dot one one dot two"),
    ("Free space of 1,234 MB", "Free space of one thousand two hundred thirty-four MB"),
    ("since 1999", "since nineteen ninety-nine"),
])
def test_ip_addresses_versions_and_thousands(text, spoken):
    assert numbers_to_words(text) == spoken


def test_the_high_voice_is_the_default_and_light_picks_medium(tmp_path, monkeypatch):
    (tmp_path / "en_US-lessac-high.onnx").write_bytes(b"x")
    (tmp_path / "en_US-lessac-medium.onnx").write_bytes(b"x")
    loaded = []
    monkeypatch.delenv("NOVA_VOICE", raising=False)
    first = Speaker(voice_loader=lambda p: loaded.append(p.name) or object(), run=lambda *a, **k: SimpleNamespace(returncode=0, stdout=""), which=lambda n: f"/usr/bin/{n}", voice_path=tmp_path)
    assert loaded == []                                   # nothing loads until the first sentence (or `engine`) needs it
    assert first.engine == "piper"
    monkeypatch.setenv("NOVA_VOICE", "light")
    Speaker(voice_loader=lambda p: loaded.append(p.name) or object(), run=lambda *a, **k: SimpleNamespace(returncode=0, stdout=""), which=lambda n: f"/usr/bin/{n}", voice_path=tmp_path).engine
    assert loaded == ["en_US-lessac-high.onnx", "en_US-lessac-medium.onnx"]


def test_closing_the_speaker_frees_the_voice_and_the_next_sentence_loads_it_again(tmp_path, monkeypatch):
    (tmp_path / "en_US-lessac-medium.onnx").write_bytes(b"x")
    monkeypatch.delenv("NOVA_VOICE", raising=False)
    loaded = []
    sp = Speaker(voice_loader=lambda p: loaded.append(p.name) or object(), run=lambda *a, **k: SimpleNamespace(returncode=0, stdout=""), which=lambda n: f"/usr/bin/{n}", voice_path=tmp_path)
    assert sp.engine == "piper" and len(loaded) == 1
    sp.close()
    assert sp._voice is None
    assert sp.engine == "piper" and len(loaded) == 2


def test_only_english_and_hindi_are_spoken():
    from assistant.tts import only_english_or_hindi as keep
    assert keep("Hello 你好 world") == "Hello world"
    assert keep("नमस्ते Nova") == "नमस्ते Nova" and keep("Café ready") == "Café ready"
    assert keep("안녕하세요") == ""


def test_the_voice_is_always_a_female_one_and_can_be_chosen():
    from assistant.tts import FEMALE_VOICES, KOKORO_SPEAKER, speaker_id
    assert KOKORO_SPEAKER in FEMALE_VOICES and FEMALE_VOICES[KOKORO_SPEAKER] == "heart"
    assert speaker_id({"NOVA_VOICE_ID": "2"}) == 2                    # af_bella
    assert speaker_id({"NOVA_VOICE_ID": "11"}) == KOKORO_SPEAKER       # 11 is a male voice: refused
    assert speaker_id({"NOVA_VOICE_ID": "banana"}) in FEMALE_VOICES
