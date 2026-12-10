"""One-time, explicit download of the offline translation model (~600 MB) that lets Nova understand Hindi and answer in it.

    .venv/bin/python tools/fetch_translate_model.py

NLLB-200 is licensed CC-BY-NC-4.0: fine for personal use, not for a commercial product (see docs/THIRD_PARTY.md)."""
from huggingface_hub import snapshot_download

from assistant import translate

if __name__ == "__main__":
    dest = translate.model_dir()
    snapshot_download(translate.MODEL, local_dir=str(dest), allow_patterns=list(translate.FILES))
    print(f"Translation model installed in {dest}")
