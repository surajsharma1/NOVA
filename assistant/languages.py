"""Which languages Nova listens for. Only English and Hindi exist: the choice is saved in Settings → Speech language and nothing else changes it."""
from __future__ import annotations

SETTING = "speech_languages"
BOTH, ENGLISH, HINDI = "en,hi", "en", "hi"
CHOICES = (BOTH, ENGLISH, HINDI)
DEFAULT = BOTH


def normalise(value) -> str:
    """One of CHOICES. Anything else (empty, a stale value, another language) becomes the default instead of widening what is listened for."""
    wanted = {p.strip().lower() for p in str(value or "").split(",") if p.strip()}
    if wanted == {"en"}:
        return ENGLISH
    if wanted == {"hi"}:
        return HINDI
    return DEFAULT


def saved() -> str:
    """The saved choice. Never raises: no database just means the default."""
    try:
        from core.db import Database
        from core.settings import Settings
        return normalise(Settings(Database()).get(SETTING))
    except Exception:                                         # noqa: BLE001
        return DEFAULT


REPLY_SETTING = "voice_language"                 # the language Nova answers and speaks in: "en" or "hi", nothing else


def normalise_reply(value) -> str:
    return HINDI if str(value or "").strip().lower() == "hi" else ENGLISH


def saved_reply() -> str:
    try:
        from core.db import Database
        from core.settings import Settings
        return normalise_reply(Settings(Database()).get(REPLY_SETTING))
    except Exception:                                         # noqa: BLE001
        return ENGLISH
