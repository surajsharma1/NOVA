"""Cuts a recording of the user saying "Hey Nova" over and over (an mp3/wav in the repo root) into one clip per phrase, so the wake detector can be
trained on the real voice and the real microphone, not only on synthetic speech.

    ffmpeg decodes the file (any format) to 16 kHz mono; speech is found by short-frame energy relative to the recording's own loudness, so it does
    not depend on how loud or quiet the microphone is."""
import subprocess
from pathlib import Path

import numpy as np

RATE = 16000
FRAME_S = 0.02
SPEECH_REL = 0.06            # a frame is speech when its RMS is this fraction of the recording's loud (95th percentile) level
JOIN_GAP_S = 0.25            # a pause shorter than this is inside a phrase ("hey ... nova"), not between two phrases
MIN_PHRASE_S, MAX_PHRASE_S = 0.3, 2.5
PAD_S = 0.15


def load_audio(path: Path) -> np.ndarray:
    """16 kHz mono float32 in -1..1, decoded with ffmpeg."""
    proc = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-f", "s16le", "-ac", "1", "-ar", str(RATE), "-"], capture_output=True, check=False)
    if proc.returncode != 0 or not proc.stdout:
        raise RuntimeError(f"ffmpeg could not read {path}: {proc.stderr.decode(errors='replace').strip()[:200]}")
    return np.frombuffer(proc.stdout, dtype="<i2").astype(np.float32) / 32768.0


def split_phrases(x: np.ndarray) -> list[np.ndarray]:
    """One array per spoken phrase, in order. Empty list when the recording holds no speech."""
    n = int(FRAME_S * RATE)
    frames = len(x) // n
    if frames == 0:
        return []
    level = np.sqrt((x[: frames * n].reshape(frames, n) ** 2).mean(axis=1))
    peak = float(np.percentile(level, 95))
    if peak < 1e-4:
        return []
    speech = level > peak * SPEECH_REL
    spans, start, last = [], None, None
    for i, on in enumerate(speech):
        if not on:
            continue
        if start is None:
            start = i
        elif (i - last) * FRAME_S > JOIN_GAP_S:
            spans.append((start, last + 1))
            start = i
        last = i
    if start is not None:
        spans.append((start, last + 1))
    pad = int(PAD_S * RATE)
    clips = [x[max(0, a * n - pad): min(len(x), b * n + pad)] for a, b in spans if MIN_PHRASE_S <= (b - a) * FRAME_S <= MAX_PHRASE_S]
    return clips


def load_phrases(path: Path) -> list[np.ndarray]:
    return split_phrases(load_audio(path))
