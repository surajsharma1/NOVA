"""Download Nova's offline voice (Piper en_US-lessac-medium, ~63 MB) after checking pinned hashes.  Run: python tools/fetch_voice_model.py"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from assistant.tts import fetch_voice

if __name__ == "__main__":
    print(fetch_voice())
