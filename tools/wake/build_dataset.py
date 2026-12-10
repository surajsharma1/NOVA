"""Builds the training set for the "Hey Nova" detector (assistant/kws.py) out of synthetic speech: NOVA's own Kokoro voices (English + Hindi
speakers, so accents vary) saying the wake phrase, near-misses ("hey nora", "hey siri", "no va"...) and ordinary sentences, mixed with room noise,
reverb and background chatter at random loudness. Every example is a 16-embedding window exactly as the live detector sees it.

    PYTHONPATH=. .venv/bin/python tools/wake/build_dataset.py WORKDIR [--quick] [--personal RECORDING]

--personal: a recording of the user saying "Hey Nova" many times (see personal.py). Those real phrases are added as wake examples, weighted
PERSONAL_BOOST times over the synthetic ones; every fourth is held out so the report shows how well the user's own voice is caught.

Writes WORKDIR/features.npz: x (rows, 1536), y (1 wake / 0 not), group (the voice id), held_out (rows from voices never used for training)."""
import argparse
import multiprocessing as mp
import pickle
import random
import re
import time
from pathlib import Path

import numpy as np

import personal
from assistant import kws
from assistant.tts import kokoro_text, load_kokoro

RATE = kws.RATE
KOKORO_DIR = Path.home() / ".local/share/nova/models/voice/kokoro-multi-lang-v1_0"
VOICES = [*range(0, 28), 31, 32, 33, 34]           # the English voices (US/GB) and the four Hindi ones, who say English in an Indian accent
HELD_OUT = {2, 13, 22, 27, 32, 34, 101}            # never trained on: they show how well a NEW voice is recognised (101 = the user's held-out phrases)
PERSONAL_TRAIN, PERSONAL_TEST = 100, 101           # voice ids of the user's own recorded phrases
PERSONAL_BOOST = 12                                # each real phrase is augmented this many times more often than a synthetic one
PERSONAL_HOLD_EVERY = 4
WAKE = ["hey nova", "hey, nova", "hi nova", "hello nova", "okay nova", "nova", "good morning nova", "hey there nova"]
NEAR_MISS = ["hey nora", "hey noah", "hey no", "hey now", "hey siri", "hey google", "hey alexa", "hey there", "hey man", "hey you", "hello there",
             "okay then", "oh no", "no way", "no thanks", "I know a lot", "a nova", "supernova", "nova scotia", "a novel idea", "innovate", "renovate",
             "hey nobody", "hey nina", "hey nola", "hey dova", "hey sofa", "okay now", "yo man", "hey bro", "hello world", "good morning", "good night",
             "hey everyone", "hey novak", "no, va", "hey mama", "hey Tara", "hey Rova", "ho ho ho", "oh wow", "hey gnome", "hey over"]
COMMANDS = ["open firefox", "what time is it", "play some music", "set a timer for five minutes", "what's the weather", "turn the volume down",
            "take a screenshot", "send a message to Tarun", "open the terminal", "how full is my disk"]
CHATTER = ["can you hear me", "I'm going to make some tea", "did you see the match yesterday", "let's have lunch at one", "that was really funny",
           "I'll call you back in a minute", "where did I put my keys", "the meeting starts at three", "it's raining again today", "pass me the salt please"]
SPEED = (0.9, 1.0, 1.1)


def resample(x, src, dst=RATE):
    """FFT resampling: also removes everything above the new Nyquist."""
    n = int(round(len(x) * dst / src))
    spec = np.fft.rfft(x)[: n // 2 + 1]
    return (np.fft.irfft(spec, n) * (n / len(x))).astype(np.float32)


def trim(x, floor=0.01):
    loud = np.flatnonzero(np.abs(x) > floor * max(float(np.abs(x).max()), 1e-6) * 10)
    return x[max(0, loud[0] - 400): loud[-1] + 400] if len(loud) else x


_engine = None


def _init():
    global _engine
    _engine = load_kokoro(KOKORO_DIR)


def synth(job):
    """(text, voice, speed) -> (job, 16 kHz float audio in -1..1)"""
    text, sid, speed = job
    a = _engine.generate(kokoro_text(text), sid=sid, speed=speed)
    return job, trim(resample(np.asarray(a.samples, dtype=np.float32), int(a.sample_rate)))


def sentences(limit):
    """Ordinary English sentences from the project's own docs: plenty of varied, realistic speech that is NOT the wake phrase."""
    root = Path(__file__).resolve().parents[2]
    text = " ".join(p.read_text(encoding="utf-8", errors="ignore") for p in (root / "README.md", root / "docs/GUIDE.md") if p.exists())
    found = [s.strip() for s in re.split(r"(?<=[.!?])\s+", re.sub(r"[`*#|>_\-]+", " ", text)) if 4 <= len(s.split()) <= 16 and re.fullmatch(r"[A-Za-z0-9 ,.'?!:;()\"]+", s.strip())]
    random.Random(1).shuffle(found)
    return [s for s in found if "nova" not in s.lower()][:limit]


def plan(quick):
    """Every utterance to synthesise: wake phrases (each with its own voice and speed), near misses, commands, chatter, sentences."""
    rng = random.Random(7)
    speeds = SPEED[:2] if quick else SPEED
    jobs = [(t, v, s) for t in WAKE for v in VOICES for s in speeds]
    jobs += [(t, v, 1.0) for t in NEAR_MISS for v in VOICES[:: 1 if not quick else 3]]
    jobs += [(t, rng.choice(VOICES), 1.0) for t in COMMANDS + CHATTER for _ in range(8 if not quick else 2)]
    jobs += [(t, rng.choice(VOICES), rng.choice(speeds)) for t in sentences(60 if quick else 320)]
    return list(dict.fromkeys(jobs))


def noise(rng, n, kind):
    """Room sounds: hiss, rumble, mains hum, keyboard clicks."""
    if kind == "hum":
        t = np.arange(n) / RATE
        return (np.sin(2 * np.pi * 50 * t) + 0.5 * np.sin(2 * np.pi * 100 * t)).astype(np.float32) * rng.uniform(0.5, 1.5)
    if kind == "clicks":
        x = np.zeros(n, dtype=np.float32)
        x[rng.integers(0, n, size=max(1, n // 4000))] = rng.uniform(-1, 1)
        return np.convolve(x, rng.standard_normal(60) * np.exp(-np.arange(60) / 8), "same").astype(np.float32) * 6
    spec = np.fft.rfft(rng.standard_normal(n))
    slope = {"white": 0.0, "pink": 0.5, "brown": 1.0}[kind]
    spec = spec / np.maximum(np.arange(len(spec)), 1) ** slope
    return np.fft.irfft(spec, n).astype(np.float32)


def reverb(rng, x):
    n = int(RATE * rng.uniform(0.08, 0.5))
    rir = rng.standard_normal(n) * np.exp(-np.arange(n) / (n / rng.uniform(3, 6)))
    rir[0] = 1.0
    return np.convolve(x, rir / np.abs(rir).sum() * 2.5)[: len(x)].astype(np.float32)


def rms(x):
    return float(np.sqrt(np.mean(x * x))) + 1e-9


def mix(rng, speech, bed, snr_db):
    bed = np.resize(bed, len(speech)) if len(bed) else np.zeros_like(speech)
    return speech + bed * (rms(speech) / rms(bed)) / (10 ** (snr_db / 20))


def background(rng, pool, n):
    """Noise for behind the speech: a room sound, or other people talking (several sentences layered)."""
    kind = rng.choice(["white", "pink", "brown", "hum", "clicks", "babble", "babble", "none", "none"])
    if kind == "none":
        return np.zeros(n, dtype=np.float32)
    if kind != "babble":
        return noise(rng, n, kind)
    layers = [np.resize(pool[rng.integers(len(pool))], n) * rng.uniform(0.4, 1.0) for _ in range(int(rng.integers(2, 5)))]
    return np.sum(layers, axis=0).astype(np.float32)


def clip(rng, parts, pool):
    """Speech parts joined with short gaps, with a lead-in and tail, then reverb and noise. Returns (samples int16-scale, [(start, end) of each part])."""
    gap = lambda: np.zeros(int(RATE * rng.uniform(0.15, 0.6)), dtype=np.float32)   # noqa: E731
    pieces, spans, pos = [np.zeros(int(RATE * rng.uniform(0.05, 1.2)), dtype=np.float32)], [], 0
    pos = len(pieces[0])
    for i, part in enumerate(parts):
        spans.append((pos, pos + len(part)))
        pieces.append(part)
        pos += len(part)
        g = gap() if i + 1 < len(parts) else np.zeros(int(RATE * rng.uniform(0.3, 0.9)), dtype=np.float32)
        pieces.append(g)
        pos += len(g)
    x = np.concatenate(pieces)
    x = x / max(float(np.abs(x).max()), 1e-6)
    if rng.random() < 0.4:
        x = reverb(rng, x)
    x = mix(rng, x, background(rng, pool, len(x)), rng.uniform(2, 28))
    return x * 32767 * rng.uniform(0.02, 0.9) / max(float(np.abs(x).max()), 1e-6), spans


def label_rows(n_rows, spans, wake_idx):
    """Per-window label: 1 just after the wake phrase ends, -1 for the stretch where it is half said or just over (left out: ambiguous), 0 otherwise."""
    lab = np.zeros(n_rows, dtype=np.int8)
    ends = np.array([kws.window_end_s(r) for r in range(n_rows)]) - kws.LEAD_PAD_S
    for i in wake_idx:
        start, end = spans[i][0] / RATE, spans[i][1] / RATE
        lab[((ends > start + 0.35 * (end - start)) & (ends < end)) | ((ends > end + 0.3) & (ends < end + 0.5))] = -1
        lab[(ends >= end) & (ends <= end + 0.3)] = 1
    return lab


def examples(features, rng, audio, pool, per_wake, per_other):
    """Yield (rows, labels, voice) for every training clip."""
    by_text, pick = {}, random.Random(3)
    for (text, sid, speed), x in audio.items():
        by_text.setdefault(text, []).append((sid, x))
    for (text, sid, speed), x in audio.items():
        wake = text in WAKE
        for _ in range((per_wake * PERSONAL_BOOST if sid >= PERSONAL_TRAIN else per_wake) if wake else per_other):
            parts, wake_idx = [x], [0] if wake else []
            if wake and rng.random() < 0.45:                     # "Hey Nova, open Firefox": what follows must not look like a wake phrase
                _, cmd = pick.choice(by_text[pick.choice([c for c in COMMANDS if c in by_text])])
                parts.append(cmd)
            samples, spans = clip(rng, parts, pool)
            rows = kws.windows(features.embeddings(kws.padded(samples)))
            if len(rows):
                yield rows, label_rows(len(rows), spans, wake_idx), sid


def personal_audio(recording: Path) -> dict:
    """The user's own phrases as audio entries (same shape as the synthetic ones): three in four train, every fourth is held out for testing."""
    phrases = personal.load_phrases(recording)
    if len(phrases) < 8:
        raise SystemExit(f"only {len(phrases)} phrases found in {recording}: need a recording with at least 8 clear repetitions of 'Hey Nova'")
    print(f"personal recording: {len(phrases)} phrases ({sum(len(p) for p in phrases) / RATE:.0f} s)", flush=True)
    return {("hey nova", PERSONAL_TEST if i % PERSONAL_HOLD_EVERY == 0 else PERSONAL_TRAIN, float(i)): p for i, p in enumerate(phrases)}


def build(workdir: Path, quick: bool, recording: Path | None = None):
    workdir.mkdir(parents=True, exist_ok=True)
    cache = workdir / "audio.pkl"
    if cache.exists():
        audio = pickle.loads(cache.read_bytes())
    else:
        jobs, t0 = plan(quick), time.time()
        print(f"synthesising {len(jobs)} utterances …", flush=True)
        with mp.Pool(max(2, (mp.cpu_count() or 4) // 2), initializer=_init) as pool:
            audio = dict(pool.imap_unordered(synth, jobs, chunksize=4))
        cache.write_bytes(pickle.dumps(audio))
        print(f"  done in {time.time() - t0:.0f} s", flush=True)
    if recording:
        audio = {**audio, **personal_audio(recording)}
    rng, features = np.random.default_rng(11), kws.WakeFeatures()
    pool_audio = [x for (t, _, _), x in audio.items() if t not in WAKE and t not in NEAR_MISS and len(x) > RATE]
    xs, ys, groups, clips = [], [], [], []
    t0 = time.time()
    for rows, lab, sid in examples(features, rng, audio, pool_audio, per_wake=2 if quick else 4, per_other=1 if quick else 2):
        keep = lab >= 0
        xs.append(rows[keep]); ys.append(lab[keep]); groups.append(np.full(int(keep.sum()), sid)); clips.append(np.full(int(keep.sum()), len(clips)))
    for _ in range(80 if quick else 600):                       # nothing but room noise / chatter, no speech aimed at anyone
        hiss = noise(rng, int(RATE * rng.uniform(1.5, 4)), str(rng.choice(["white", "pink", "brown", "hum", "clicks"])))
        noise_clip, _ = clip(rng, [hiss], pool_audio)
        rows = kws.windows(features.embeddings(kws.padded(noise_clip)))
        if len(rows):
            xs.append(rows); ys.append(np.zeros(len(rows), dtype=np.int8)); groups.append(np.full(len(rows), -1)); clips.append(np.full(len(rows), len(clips)))
    x, y, g, c = np.concatenate(xs).astype(np.float32), np.concatenate(ys), np.concatenate(groups), np.concatenate(clips)
    np.savez_compressed(workdir / "features.npz", x=x, y=y, group=g, clip=c, held_out=np.isin(g, list(HELD_OUT)))
    print(f"{len(x)} rows ({int(y.sum())} wake) in {time.time() - t0:.0f} s -> {workdir / 'features.npz'}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("workdir", type=Path)
    ap.add_argument("--quick", action="store_true", help="a small set, to check the pipeline end to end")
    ap.add_argument("--personal", type=Path, help="a recording of the user saying 'Hey Nova' repeatedly")
    a = ap.parse_args()
    build(a.workdir, a.quick, a.personal)
