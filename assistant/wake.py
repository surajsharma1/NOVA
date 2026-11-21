"""Wake phrase detection on a transcript. Speech-to-text often mishears "nova" ("noah", "nover", "no va"), so the phrase is
matched loosely, and whatever follows it is returned as the command ("hey nova open firefox" -> "open firefox")."""
import re
from difflib import SequenceMatcher

GREETINGS = frozenset({"hey", "hi", "hello", "okay", "ok", "yo", "hay", "he", "a", "hola", "howdy", "greetings", "namaste", "sup", "wassup", "hiya",
                       "good", "morning", "afternoon", "evening", "night", "there", "hallo", "hullo", "heya"})
NAME_VARIANTS = frozenset({"nova", "noah", "novah", "nover", "novo", "norva", "nowa", "noba", "nobra", "novar", "novia", "nuva", "nawa", "nobha"})
NOT_A_NAME = frozenset({"no", "now", "not", "know", "new", "note", "nope", "nowhere", "noon", "north", "novel"})   # "hey now" is not a call
MAX_WORDS_BEFORE_NAME = 3        # the phrase must open the utterance; "...nova..." deep in a sentence is not a call
_TOKEN = re.compile(r"[a-z']+")
_SPLIT_NAME = re.compile(r"\b(?:no|know) va\b")


def _is_name(word: str) -> bool:
    if word in NOT_A_NAME:
        return False
    return word in NAME_VARIANTS or SequenceMatcher(None, word, "nova").ratio() >= 0.7


def strip_wake(text: str):
    """Command after the wake phrase; "" if only the wake phrase was said; None if it was not said."""
    spoken = _SPLIT_NAME.sub("nova", text.lower())
    tokens = list(_TOKEN.finditer(spoken))
    for i, tok in enumerate(tokens[:MAX_WORDS_BEFORE_NAME + 1]):
        word = tok.group()
        greeted = i > 0 and all(t.group() in GREETINGS for t in tokens[:i])      # "Hello Nova", "Good morning Nova", "Hey there Nova"
        bare = i == 0 and word == "nova"        # "Nova, open firefox"
        if (greeted and _is_name(word)) or bare:
            return spoken[tok.end():].strip(" ,.!?:;-")
    return None


def mentions_nova(text: str) -> bool:
    """Is her name anywhere in `text` ("Nova stop", "okay Nova", "hey, Noah")? Used on audio recorded while she was silent, so it is clean."""
    return any(_is_name(w) for w in re.findall(r"[a-z']+", _SPLIT_NAME.sub("nova", text.lower())) if w not in NOT_A_NAME)
