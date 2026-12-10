"""Settings the assistant may read or change: a short, fixed whitelist of harmless display and language choices.
Nothing else is reachable from here: no keys, passwords, tokens, vault or lock settings, no commands, no folders."""
from assistant.sections.base import SectionBase, SectionError
from assistant.sections.match import norm
from assistant.toolkit import ToolResult, _t

# spoken name -> (settings key, {spoken value -> stored value}, how to say each stored value)
SETTINGS = {
    "theme_source": ("theme_source", {"nova": "nova", "dark": "nova", "own": "nova", "novas own": "nova", "nova s own": "nova", "system": "system", "desktop": "system",
                                      "kde": "system", "default": "system", "light": "system"},
                     {"nova": "NOVA's own theme", "system": "the desktop's colours"}),
    "performance": ("performance", {"full": "full", "animated": "full", "high": "full", "efficient": "efficient", "battery": "efficient", "battery saver": "efficient",
                                    "power saving": "efficient", "low": "efficient", "low power": "efficient"},
                    {"full": "full (animated backdrop)", "efficient": "efficient (still backdrop)"}),
    "speech_languages": ("speech_languages", {"english": "en", "en": "en", "hindi": "hi", "hi": "hi", "both": "en,hi", "english and hindi": "en,hi", "en hi": "en,hi"},
                         {"en": "English", "hi": "Hindi", "en,hi": "English and Hindi"}),
    "voice_language": ("voice_language", {"english": "en", "en": "en", "hindi": "hi", "hi": "hi"}, {"en": "English", "hi": "Hindi"}),
}
ALIASES = {"theme": "theme_source", "theme source": "theme_source", "appearance": "theme_source", "colours": "theme_source", "colors": "theme_source",
           "dark mode": "theme_source", "performance": "performance", "performance mode": "performance",
           "speech language": "speech_languages", "speech languages": "speech_languages", "listening language": "speech_languages", "language i speak": "speech_languages",
           "reply language": "voice_language", "voice language": "voice_language", "answer language": "voice_language", "spoken language": "voice_language"}
ALLOWED_SAY = "I can only change the theme, the performance mode, the language I listen for and the language I answer in."
NEXT_START = {"performance": " It applies the next time NOVA starts."}


def _key(name: str) -> str:
    key = ALIASES.get(norm(name)) or (norm(name).replace(" ", "_") if norm(name).replace(" ", "_") in SETTINGS else "")
    if not key:
        raise SectionError(ALLOWED_SAY)
    return key


class Settings(SectionBase):
    TOOLS = (
        _t("get_setting", "read one of NOVA's display or language settings: theme, performance, speech_language or reply_language", "read", name=str),
        _t("set_setting", "change one of NOVA's display or language settings. name: theme (value nova/dark or system), performance (full or efficient), "
           "speech_language (english, hindi or both), reply_language (english or hindi). Nothing else can be changed this way", "act", name=str, value=str),
    )

    def get_setting(self, name: str) -> ToolResult:
        key = _key(name)
        stored = str(self.api("settings.getAll").get(key, ""))
        said = SETTINGS[key][2].get(stored, stored)
        return ToolResult(True, f"The {norm(name)} setting is {said}.")

    def set_setting(self, name: str, value: str) -> ToolResult:
        key = _key(name)
        wanted = SETTINGS[key][1].get(norm(value))
        if wanted is None:
            raise SectionError(f"For {norm(name)} I can use: {', '.join(sorted(set(SETTINGS[key][1])))}.")
        stored = self.api("settings.set", {"key": key, "value": wanted}).get(key, wanted)
        said = SETTINGS[key][2].get(stored, stored)
        return ToolResult(True, f"Set {norm(name)} to {said}.{NEXT_START.get(key, '')}")
