"""Teach Nova your voice: read six sentences aloud, then turn on "Only my voice" (Settings → Voice, or --on).
    python tools/enroll_voice.py [--on] [--forget]"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from assistant import voiceprint  # noqa: E402
from core.db import Database  # noqa: E402
from core.settings import Settings  # noqa: E402


def main(argv) -> int:
    if "--forget" in argv:
        voiceprint.forget()
        Settings(Database()).set(voiceprint.SETTING, "0")
        print("voiceprint removed; Nova obeys everyone again")
        return 0
    result = voiceprint.enrol_from_mic()
    print(result["message"], result["scores"])
    if result["ok"] and "--on" in argv:
        Settings(Database()).set(voiceprint.SETTING, "1")
        print("Only your voice is obeyed from the next start")
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
