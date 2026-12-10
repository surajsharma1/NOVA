"""Measure what NOVA's speech models really cost on THIS laptop: memory, CPU time and accuracy, each model in its own process.

    .venv/bin/python tools/speech_bench.py stt --models tiny.en base.en small.en large-v3-turbo --threads 2 4
    .venv/bin/python tools/speech_bench.py tts --engines kokoro piper-medium piper-high

The test audio is made once from COMMANDS with several Kokoro voices, half of it with room noise added, and cached in --cache.
CPU seconds per audio second is the number that decides heat and fan speed; peak MB is what fills RAM."""
import argparse
import json
import os
import re
import subprocess
import sys
import time
import wave
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

COMMANDS = ["Hey Nova", "open Firefox", "open Konsole and type ls", "what apps are open", "how much disk space do I have", "set the volume to forty", "turn the volume down",
            "play Blinding Lights on Spotify", "search for Python tutorials", "take a screenshot", "lock the screen", "what time is it", "switch to Chrome",
            "what is using my CPU", "open the downloads folder", "mute the sound", "go to github dot com", "press control T", "next song", "close the assistant",
            "message Tarun saying I will be late", "open Kate", "find my resume file", "empty the trash", "how much battery is left", "pause the music",
            "write an email to Priya about the invoice", "what is the date today"]
VOICES = (0, 3, 6)                          # Kokoro speaker ids: a spread of voices
RATE = 16000
NUMBERS = {"forty": "40", "fifty": "50", "thirty": "30", "twenty": "20", "ten": "10"}


def norm(text: str) -> list:
    words = re.sub(r"[^a-z0-9 ]", " ", text.lower().replace("-", " ")).split()
    return [NUMBERS.get(w, w) for w in words]


def wer(ref: list, hyp: list) -> int:
    d = list(range(len(hyp) + 1))
    for i, r in enumerate(ref, 1):
        prev, d[0] = d[0], i
        for j, h in enumerate(hyp, 1):
            prev, d[j] = d[j], min(d[j] + 1, d[j - 1] + 1, prev + (r != h))
    return d[-1]


def rss_mb(key="VmRSS") -> float:
    for line in Path("/proc/self/status").read_text().splitlines():
        if line.startswith(key):
            return int(line.split()[1]) / 1024
    return 0.0


def make_audio(cache: Path) -> list:
    """[(text, int16 16 kHz array)] — synthesised once, then reused so every model hears identical audio."""
    cache.mkdir(parents=True, exist_ok=True)
    index = cache / "clips.json"
    if index.exists():
        return [(c["text"], np.load(cache / c["file"])) for c in json.loads(index.read_text())]
    from assistant.tts import kokoro_text, load_kokoro, voice_dir
    tts = load_kokoro(voice_dir() / "kokoro-multi-lang-v1_0")
    rng, clips = np.random.default_rng(1), []
    for v_i, sid in enumerate(VOICES):
        for t_i, text in enumerate(COMMANDS):
            audio = tts.generate(kokoro_text(text), sid=sid, speed=1.0)
            x = np.asarray(audio.samples, dtype=np.float32)
            x = np.interp(np.linspace(0, len(x) - 1, int(len(x) * RATE / audio.sample_rate)), np.arange(len(x)), x)
            if (v_i + t_i) % 2:                                        # half the clips get room noise at about 18 dB below the voice
                x = x + rng.normal(0, np.sqrt(np.mean(x ** 2)) * 0.125, len(x))
            x = np.concatenate([np.zeros(RATE // 4), x, np.zeros(RATE // 4)])
            name = f"{v_i}_{t_i}.npy"
            np.save(cache / name, (np.clip(x, -1, 1) * 32767).astype("<i2"))
            clips.append({"text": text, "file": name})
    index.write_text(json.dumps(clips))
    return [(c["text"], np.load(cache / c["file"])) for c in clips]


def worker_stt(model: str, cache: Path) -> dict:
    from assistant.stt import LocalStt
    clips = make_audio(cache)
    base = rss_mb()
    stt = LocalStt(model)                                              # loads and warms up exactly as NOVA does
    loaded = rss_mb()
    cpu0, wall0, errors, words, audio_s, exact = time.process_time(), time.perf_counter(), 0, 0, 0.0, 0
    for text, pcm in clips:
        heard = stt.transcribe(pcm.tobytes())
        ref, hyp = norm(text), norm(heard)
        errors, words, exact = errors + wer(ref, hyp), words + len(ref), exact + (ref == hyp)
        audio_s += len(pcm) / RATE
    cpu, wall = time.process_time() - cpu0, time.perf_counter() - wall0
    return {"model": model, "ram_mb": round(loaded - base), "peak_mb": round(rss_mb("VmHWM") - base), "wer": round(errors / words, 4), "exact": round(exact / len(clips), 3),
            "cpu_s_per_audio_s": round(cpu / audio_s, 3), "latency_s": round(wall / len(clips), 2), "clips": len(clips)}


def worker_tts(engine: str) -> dict:
    from assistant.tts import kokoro_text, load_kokoro, speech_text, voice_dir
    d, sentences = voice_dir(), COMMANDS + ["You have three windows open, and your disk is half full with a hundred gigabytes free."]
    base = rss_mb()
    if engine == "kokoro":
        tts = load_kokoro(d / "kokoro-multi-lang-v1_0")
        synth = lambda t: len((a := tts.generate(kokoro_text(t), sid=0, speed=1.0)).samples) / a.sample_rate           # noqa: E731
    else:
        from piper import PiperVoice
        voice = PiperVoice.load(str(d / f"en_US-lessac-{engine.split('-')[1]}.onnx"))
        def synth(t):
            import io
            buf = io.BytesIO()
            with wave.open(buf, "wb") as w:
                voice.synthesize_wav(speech_text(t), w)
            buf.seek(0)
            with wave.open(buf, "rb") as r:
                return r.getnframes() / r.getframerate()
    synth("warm up")
    loaded = rss_mb()
    cpu0, wall0, audio_s = time.process_time(), time.perf_counter(), 0.0
    for s in sentences:
        audio_s += synth(s)
    return {"engine": engine, "ram_mb": round(loaded - base), "peak_mb": round(rss_mb("VmHWM") - base), "cpu_s_per_audio_s": round((time.process_time() - cpu0) / audio_s, 3),
            "realtime_factor": round((time.perf_counter() - wall0) / audio_s, 3)}


def run_worker(args: list, threads: int) -> dict:
    env = {**os.environ, "NOVA_STT_THREADS": str(threads), "OMP_NUM_THREADS": str(threads)}
    out = subprocess.run([sys.executable, str(Path(__file__)), "worker", *args], capture_output=True, text=True, env=env)
    if out.returncode:
        return {"error": out.stderr.strip().splitlines()[-1] if out.stderr.strip() else "failed"}
    return json.loads(out.stdout.strip().splitlines()[-1])


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=["stt", "tts", "worker"])
    ap.add_argument("rest", nargs="*")
    ap.add_argument("--models", nargs="+", default=["tiny.en", "base.en", "small.en", "large-v3-turbo"])
    ap.add_argument("--engines", nargs="+", default=["kokoro", "piper-medium", "piper-high"])
    ap.add_argument("--threads", nargs="+", type=int, default=[2])
    ap.add_argument("--cache", default=str(Path.home() / ".cache" / "nova-speech-bench"))
    a = ap.parse_args()
    if a.mode == "worker":
        kind, name = a.rest[:2]
        print(json.dumps(worker_stt(name, Path(a.cache)) if kind == "stt" else worker_tts(name)))
    elif a.mode == "stt":
        make_audio(Path(a.cache))
        for t in a.threads:
            for m in a.models:
                print(json.dumps({"threads": t, **run_worker(["stt", m, "--cache", a.cache], t)}), flush=True)
    else:
        for e in a.engines:
            print(json.dumps(run_worker(["tts", e], 2)), flush=True)


if __name__ == "__main__":
    main()
