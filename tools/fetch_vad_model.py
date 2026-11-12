"""One-time download of the Silero VAD model (2 MB) used to tell speech from noise while listening.
Run:  .venv/bin/python tools/fetch_vad_model.py        (NOVA still works without it, with a simpler detector)"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from core.vad import fetch_model, model_path  # noqa: E402

if model_path().is_file():
    print(f"Already installed: {model_path()}")
else:
    print(f"Downloaded and verified: {fetch_model()}")
