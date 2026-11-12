"""Spot questions in the other side's speech, so the assistant can show 'what was asked' without being told."""
import re

_OPENERS = (
    "what", "why", "how", "when", "where", "who", "whom", "whose", "which",
    "can", "could", "would", "will", "shall", "should", "do", "does", "did", "is", "are", "was", "were", "have", "has",
    "may", "might", "tell me", "explain", "describe", "walk me through", "give me", "share", "talk about",
)
_OPENER_RE = re.compile(r"^(?:and |so |okay |ok |alright |now |then |but )?(?:" + "|".join(re.escape(o) for o in _OPENERS) + r")\b", re.I)
_SPLIT = re.compile(r"(?<=[.!?])\s+")


def is_question(text: str) -> bool:
    t = (text or "").strip()
    if len(t.split()) < 2:
        return False
    if t.endswith("?"):
        return True
    return bool(_OPENER_RE.match(t)) and len(t.split()) >= 4     # unpunctuated: needs a question opener and some length


def last_question_sentence(text: str) -> str:
    """The question inside a longer utterance ('Thanks. So what is your notice period?')."""
    parts = [p.strip() for p in _SPLIT.split((text or "").strip()) if p.strip()]
    for p in reversed(parts):
        if is_question(p):
            return p
    return text.strip()
