"""Settings -> Voice: pick her voice (female English voices only); it applies from the next sentence, no restart, and can be previewed without saving."""
import sqlite3

import pytest

from assistant import tts
from core.bridge import ApiError


@pytest.fixture
def db(tmp_path):
    from core.db import Database
    return Database(tmp_path / "n.db")


def test_the_voice_list_has_only_female_voices_with_the_current_one_marked(db):
    from core.voice import voice_list
    rows = voice_list(current=3)
    assert [r["id"] for r in rows] == list(tts.FEMALE_VOICES) and all(r["name"] for r in rows)
    assert [r["id"] for r in rows if r["current"]] == [3]
    assert {r["accent"] for r in rows} == {"American", "British"}


def test_choosing_a_voice_is_saved_and_used_by_the_very_next_sentence(db, monkeypatch):
    from core.settings import Settings
    from core.voice import choose_voice
    monkeypatch.delenv("NOVA_VOICE_ID", raising=False)
    s = Settings(db)
    choose_voice(s, 2)
    monkeypatch.setattr("core.db.Database", lambda *a, **k: db)          # speaker_id() reads the saved choice every time it speaks
    assert tts.speaker_id() == 2
    choose_voice(s, 10)
    assert tts.speaker_id() == 10


def test_a_male_or_unknown_voice_is_refused(db):
    from core.settings import Settings
    from core.voice import choose_voice
    for bad in (11, 99, "x", None):
        with pytest.raises(ApiError):
            choose_voice(Settings(db), bad)


def test_the_page_reads_and_writes_the_voice_through_the_settings_api(tmp_path):
    from core.api import build_dispatcher
    from core.db import Database
    d = build_dispatcher(Database(tmp_path / "n.db"))
    assert d.call("settings.getAll", {})["data"]["voice_speaker"] == tts.KOKORO_SPEAKER
    assert d.call("settings.set", {"key": "voice_speaker", "value": 6})["ok"]
    assert d.call("settings.getAll", {})["data"]["voice_speaker"] == 6
    assert not d.call("settings.set", {"key": "voice_speaker", "value": 11})["ok"]
    voices = d.call("voice.list", {})["data"]
    assert [v["id"] for v in voices if v["current"]] == [6]


def test_a_preview_speaks_a_sample_in_that_voice_without_saving_it():
    from core.voice import preview
    said = []
    speaker = type("S", (), {"stop": lambda self: said.append("stop"), "speak": lambda self, text, voice_id=None: said.append((text, voice_id))})()
    preview(speaker, 7)
    assert said[0] == "stop" and said[1][1] == 7 and "Nova" in said[1][0]
    with pytest.raises(ApiError):
        preview(speaker, 12)


def test_speaking_with_a_chosen_voice_uses_that_voice_only_for_that_sentence(tmp_path, monkeypatch):
    from types import SimpleNamespace
    monkeypatch.delenv("NOVA_VOICE", raising=False)
    (tmp_path / "kokoro-multi-lang-v1_0").mkdir()
    for f in ("model.onnx", "voices.bin", "tokens.txt"):
        (tmp_path / "kokoro-multi-lang-v1_0" / f).write_bytes(b"x")
    used = []
    fake = SimpleNamespace(generate=lambda text, sid, speed: used.append(sid) or SimpleNamespace(samples=[0.0] * 240, sample_rate=24000))
    sp = tts.Speaker(kokoro_loader=lambda d: fake, run=lambda *a, **k: SimpleNamespace(returncode=0, stdout=""), which=lambda n: f"/usr/bin/{n}", voice_path=tmp_path,
                     popen=lambda *a, **k: SimpleNamespace(wait=lambda timeout=None: 0, terminate=lambda: None, kill=lambda: None))
    monkeypatch.setenv("NOVA_VOICE_ID", "3")
    sp.speak("Hello there", voice_id=10)
    sp.speak("And again")
    assert used == [10, 3]
