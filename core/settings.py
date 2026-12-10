"""Key/value settings stored in SQLite, with defaults."""
DEFAULTS = {
    "editor_cmd": "code",
    "terminal_cmd": "konsole",
    "start_in_tray": "0",
    "mic_source": "",          # "" = this device's built-in microphone; otherwise the name of the input chosen in Settings
    "speech_languages": "en,hi",   # the only languages Nova listens for: "en,hi", "en" or "hi" (assistant/languages.py)
    "owner_voice_only": "0",       # 1 = only the voice enrolled in Settings → Voice is obeyed (assistant/voiceprint.py)
    "voice_speaker": "3",          # her Kokoro voice: a female English one, chosen in Settings -> Voice (core/voice.py)
    "voice_language": "en",        # the language Nova answers and speaks in: "en" or "hi" (assistant/languages.py)
    "performance": "full",         # "full": the animated 3D backdrop (default); "efficient": still background, animations only while NOVA is in use
    "theme_source": "system",      # "system": colours follow the KDE colour scheme; "nova": NOVA's own
    "assistant_brain": "nova",     # "nova": the small FunctionGemma model picks tools first and the AI provider handles what it can't; "provider": the AI provider alone
    "assistant_local_only": "0",   # 1 = never send anything to a cloud AI: open questions become a web search
    "listen_always": "0",      # 1 = the microphone stays open for "Hey Nova"; 0 (default) = it opens only on the shortcut / "Talk to Nova" (see assistant/listen_mode.py)
}


class Settings:
    def __init__(self, db):
        self._db = db

    def get(self, key: str) -> str:
        row = self._db.query_one("SELECT value FROM settings WHERE key=?", (key,))
        return row["value"] if row else DEFAULTS.get(key, "")

    def set(self, key: str, value) -> None:
        self._db.execute(
            "INSERT INTO settings(key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (key, str(value)),
        )

    def get_bool(self, key: str) -> bool:
        return self.get(key) == "1"

    def all(self) -> dict:
        out = dict(DEFAULTS)
        out.update({r["key"]: r["value"] for r in self._db.query("SELECT key, value FROM settings")})
        return out
