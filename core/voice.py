"""Nova's voice: which Kokoro voice she speaks with (Settings -> Voice). Only female English voices can be chosen. The choice is saved, and because the voice is read
before every sentence it applies from her very next sentence: nothing restarts."""
from assistant.tts import FEMALE_VOICES, KOKORO_SPEAKER
from core.bridge import ApiError

SETTING = "voice_speaker"
SAMPLE = "Hi, I'm Nova. This is how I sound. How can I help you today?"


def _valid(voice_id) -> int:
    if isinstance(voice_id, bool) or not str(voice_id).strip().isdigit() or int(str(voice_id)) not in FEMALE_VOICES:
        raise ApiError("Choose one of the listed voices.")
    return int(str(voice_id))


def saved_voice(settings) -> int:
    raw = str(settings.get(SETTING) or "").strip()
    return int(raw) if raw.isdigit() and int(raw) in FEMALE_VOICES else KOKORO_SPEAKER


def voice_list(current: int) -> list:
    """Every voice she can use: {id, name, accent, current}."""
    return [{"id": i, "name": name.capitalize(), "accent": "British" if i >= 20 else "American", "current": i == current} for i, name in FEMALE_VOICES.items()]


def choose_voice(settings, voice_id) -> int:
    settings.set(SETTING, str(_valid(voice_id)))
    return int(settings.get(SETTING))


def preview(speaker, voice_id) -> None:
    """Say a short sample in that voice, without saving it (the sentence being spoken, if any, is cut off first)."""
    speaker.stop()
    speaker.speak(SAMPLE, voice_id=_valid(voice_id))


def start_preview(speaker, voice_id, done=lambda: None) -> None:
    """Validate, then speak the sample on a worker thread (the voice may need a moment to load), so the Settings page never waits for the audio."""
    import threading
    voice_id = _valid(voice_id)

    def run():
        try:
            preview(speaker, voice_id)
        finally:
            done()

    threading.Thread(target=run, daemon=True, name="nova-voice-preview").start()
