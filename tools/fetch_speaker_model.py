"""One-time download of the speaker-recognition model (26 MB) used to answer only to the owner's voice."""
import hashlib
import sys
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from assistant import voiceprint  # noqa: E402


def main() -> int:
    dest = voiceprint.model_path()
    dest.parent.mkdir(parents=True, exist_ok=True)
    with urllib.request.urlopen(voiceprint.MODEL_URL, timeout=120) as r:
        data = r.read()
    if hashlib.sha256(data).hexdigest() != voiceprint.MODEL_SHA256:
        print("checksum mismatch: not saved")
        return 1
    dest.write_bytes(data)
    print("saved", dest)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
