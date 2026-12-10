"""tools/wake/personal.py: cutting a recording of repeated "Hey Nova" into one clip per phrase."""
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools" / "wake"))
import personal  # noqa: E402

RATE = personal.RATE


def _burst(seconds, amp=0.3):
    t = np.arange(int(seconds * RATE)) / RATE
    return (amp * np.sin(2 * np.pi * 220 * t) * np.sin(2 * np.pi * 3 * t) ** 2 + 0.3 * amp * np.sin(2 * np.pi * 700 * t)).astype(np.float32)


def _recording(n, gap=0.8, amp=0.3, noise=0.002):
    rng = np.random.default_rng(0)
    parts = [np.zeros(int(gap * RATE), np.float32)]
    for _ in range(n):
        parts += [_burst(0.9, amp), np.zeros(int(gap * RATE), np.float32)]
    x = np.concatenate(parts)
    return x + rng.normal(0, noise, len(x)).astype(np.float32)


def test_one_clip_per_phrase():
    assert len(personal.split_phrases(_recording(7))) == 7


def test_works_on_a_quiet_microphone_too():
    assert len(personal.split_phrases(_recording(5, amp=0.01, noise=0.0001))) == 5


def test_a_short_pause_inside_a_phrase_does_not_split_it():
    word = _burst(0.4)
    x = np.concatenate([np.zeros(RATE, np.float32), word, np.zeros(int(0.15 * RATE), np.float32), word, np.zeros(RATE, np.float32)])
    assert len(personal.split_phrases(x)) == 1


def test_silence_and_clicks_give_no_phrases():
    assert personal.split_phrases(np.zeros(RATE * 3, np.float32)) == []
    assert personal.split_phrases(np.zeros(10, np.float32)) == []
    click = np.zeros(RATE * 2, np.float32)
    click[RATE] = 0.9
    assert personal.split_phrases(click) == []                 # far shorter than a spoken phrase


def test_clips_carry_a_little_padding():
    clips = personal.split_phrases(_recording(3))
    assert all(0.9 < len(c) / RATE < 1.4 for c in clips)


def test_unreadable_file_is_reported(tmp_path):
    bad = tmp_path / "nope.mp3"
    bad.write_bytes(b"not audio")
    with pytest.raises(RuntimeError, match="ffmpeg could not read"):
        personal.load_audio(bad)


def test_the_real_recording_when_present():
    rec = next(Path(__file__).resolve().parents[1].glob("Record*.mp3"), None)
    if rec is None:
        pytest.skip("no personal recording in the repo root")
    assert 8 <= len(personal.load_phrases(rec)) <= 40
