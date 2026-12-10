"""One-time download of the two feature models the "Hey Nova" detector needs (openWakeWord, 2.4 MB in all), checked against pinned hashes.
Run:  .venv/bin/python tools/wake/fetch_features.py        (NOVA still works without them: Whisper is then the wake gate, as before)"""
import hashlib
import sys
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from assistant.kws import model_dir  # noqa: E402

BASE = "https://github.com/dscripka/openWakeWord/releases/download/v0.5.1/"
FILES = {"melspectrogram.onnx": "ba2b0e0f8b7b875369a2c89cb13360ff53bac436f2895cced9f479fa65eb176f",
         "embedding_model.onnx": "70d164290c1d095d1d4ee149bc5e00543250a7316b59f31d056cff7bd3075c1f"}
MAX_BYTES = 5_000_000


def fetch(name: str, sha256: str, directory: Path) -> Path:
    dest = directory / name
    if dest.is_file() and hashlib.sha256(dest.read_bytes()).hexdigest() == sha256:
        return dest
    with urllib.request.urlopen(urllib.request.Request(BASE + name, headers={"User-Agent": "NOVA/1.0"}), timeout=120) as r:
        data = r.read(MAX_BYTES)
    if hashlib.sha256(data).hexdigest() != sha256:
        raise ValueError(f"{name} does not match the expected checksum")
    directory.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(".part")
    tmp.write_bytes(data)
    tmp.replace(dest)
    return dest


if __name__ == "__main__":
    for file_name, digest in FILES.items():
        print(f"ok: {fetch(file_name, digest, model_dir())}")
