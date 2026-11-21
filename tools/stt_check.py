"""Compare speech models on YOUR voice. Run from the project folder:
    .venv/bin/python tools/stt_check.py                       # 5 s clips, models: small.en medium.en large-v3-turbo
    .venv/bin/python tools/stt_check.py --models medium large-v3 --seconds 4 --rounds 5
Say the phrase it shows (e.g. "open Chrome"), then read which model heard it right and how long it took."""
import argparse
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from assistant.mic import pick_source          # noqa: E402
from assistant.stt import RATE, LocalStt       # noqa: E402

PHRASES = ["open Chrome", "what is the capital of France", "open Firefox", "set volume to forty", "search for Python tutorials"]


def record(seconds: int) -> bytes:
    source, _ = pick_source()
    cmd = ["ffmpeg", "-loglevel", "quiet", "-f", "pulse", "-i", source, "-t", str(seconds), "-ac", "1", "-ar", str(RATE), "-f", "s16le", "-"]
    return subprocess.run(cmd, capture_output=True, check=True).stdout


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--models", nargs="+", default=["small.en", "medium.en", "large-v3-turbo"])
    ap.add_argument("--seconds", type=int, default=5)
    ap.add_argument("--rounds", type=int, default=len(PHRASES))
    a = ap.parse_args()
    models = {m: LocalStt(m) for m in a.models}
    hits = dict.fromkeys(models, 0)
    for i in range(a.rounds):
        phrase = PHRASES[i % len(PHRASES)]
        input(f"\n[{i + 1}/{a.rounds}] Press Enter, then say: \"{phrase}\" ")
        pcm = record(a.seconds)
        for name, stt in models.items():
            t = time.perf_counter()
            text = stt.transcribe(pcm)
            ok = " ".join(text.lower().replace(",", "").replace(".", "").split()) == phrase.lower()
            hits[name] += ok
            print(f"  {name:16} {'OK ' if ok else 'BAD'} {time.perf_counter() - t:4.1f}s  {text!r}")
    print("\nScore:", ", ".join(f"{m}: {h}/{a.rounds}" for m, h in hits.items()))


if __name__ == "__main__":
    main()
