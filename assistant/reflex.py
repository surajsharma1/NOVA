"""Reflex layer: several quick commands in one breath ("open Firefox and turn the volume down").

The clause-splitting rule is ported from Nus Companion's reflex router (src/reflex/router.js, by Pranav Desu, MIT as declared in its package.json):
"and" / "then" only split a sentence when a command verb follows, so "salt and pepper" stays whole. What may run on this fast path is NOVA's
own policy: only simple, reversible actions, every clause must be understood, and anything that takes free text, powers the computer down
or needs a spoken yes goes the normal (single-intent) way instead."""
import re
import time

from assistant.intents import Intent, parse

MAX_CLAUSES = 4

_VERBS = (r"(?:can you |could you |please |lets |let's |now )*(?:open|launch|start|search|google|look up|type|write|create|make|close|switch|snap|move|take|go to|"
          r"play|pause|mute|unmute|turn|add|remember|remind|what|help|show|teach|walk me|guide me|explain|how do i|how can i|how to|where is|where's|where are|"
          r"where do i|point|maximize|minimize|lock|lower|raise|skip|next|previous)")
_SPLIT = re.compile(rf"\s*(?:[,.;!?]+\s+(?={_VERBS}\b)|(?:,?\s*\band then\b|,?\s*\bthen\b|,?\s*\band\b)\s+(?={_VERBS}\b))", re.I)

# Clauses that may run back to back: each is a single local action the user can undo or ignore.
FAST_SAFE = frozenset({
    "open_app", "close_app", "switch_to", "show_nova", "hide_nova", "open_folder", "open_url", "open_tab", "screenshot", "open_screenshot",
    "volume_set", "volume_change", "volume_mute", "volume_unmute", "media_toggle", "media_next", "media_previous",
    "time", "date", "battery", "system_status", "ip_address", "disk_usage", "list_windows", "top_processes",
})


def split_clauses(text: str) -> list:
    return [c.strip() for c in _SPLIT.split(text or "") if c and c.strip()]


def plan_clauses(text: str, parser=parse):
    """The intents to run in order, or None when this is not a compound of simple commands (the normal path then handles the sentence)."""
    clauses = split_clauses(text)
    if not 2 <= len(clauses) <= MAX_CLAUSES:
        return None
    intents = [parser(c) for c in clauses]
    return intents if all(isinstance(i, Intent) and i.name in FAST_SAFE for i in intents) else None


# ---------- streaming: act on a clause while the sentence is still being spoken ----------
EARLY_TTL_S = 15
_squash = lambda t: re.sub(r"[^a-z0-9]", "", str(t).lower())


def intent_key(intent: Intent) -> tuple:
    return intent.name, tuple(_squash(v) for _, v in sorted(intent.args.items()) if not isinstance(v, bool))


class EarlyFire:
    """Decides, from the partial transcripts of a sentence still being spoken, which clauses may run NOW. Only "open <an app that exists>" ever
    does, and only once the clause is certain: another clause has begun after it, or the very same words came twice in a row. The final pass
    then skips what already ran (`remaining`), so nothing runs twice."""

    def __init__(self, clock=time.monotonic):
        self._clock = clock
        self.reset()

    def reset(self) -> None:
        self._prev, self._fired, self.says, self._at = [], [], [], 0.0

    @property
    def fired(self) -> bool:
        return bool(self._fired) and self._clock() - self._at <= EARLY_TTL_S

    def feed(self, text: str, parser=parse, known=lambda intent: False) -> list:
        clauses = split_clauses(text)
        ready = []
        for i, clause in enumerate(clauses):
            intent = parser(clause)
            if intent.name not in FAST_SAFE:                   # a note, a reminder, typed text: what follows is part of it, never a command
                break
            finished = i < len(clauses) - 1 or (i < len(self._prev) and self._prev[i] == _squash(clause))
            if not finished:
                continue
            if intent.name == "open_app" and known(intent) and intent_key(intent) not in self._fired:
                self._fired.append(intent_key(intent))
                self._at = self._clock()
                ready.append(intent)
        self._prev = [_squash(c) for c in clauses]
        return ready

    def remaining(self, intents: list) -> list:
        """The final sentence's intents minus those that already ran (each fired one is used up once)."""
        left, fired = [], list(self._fired)
        for intent in intents:
            key = intent_key(intent)
            if key in fired:
                fired.remove(key)
            else:
                left.append(intent)
        return left


# ---------- dictation: "type ..." is the person's sentence, not a command ----------
_POLITE = r"(?:(?:can|could|would) you |please |lets |let's |now |and |then |just )*"
_AFTER_VERB = r"(?:\s*[,.:;!?]+\s*|\s+)"
_IT_DOWN = r"(?:type|write)\s+(?:this|that|these|those|it)\s+(?:down|out|in|up)"
_TYPE_VERB = rf"(?:{_IT_DOWN}|type(?:\s+(?:out|in))?|write(?:\s+(?:down|out))?|enter)"
_TYPE_OPEN = re.compile(rf"^{_POLITE}(?:{_TYPE_VERB}){_AFTER_VERB}(?!a title|the title)", re.I)
_DICTATE_TYPE = re.compile(rf"^{_POLITE}type\b(?!\s+of\b)", re.I)
_DICTATE_WRITE = re.compile(rf"^{_POLITE}write\b", re.I)
_WRITE_IT_DOWN = re.compile(rf"^{_POLITE}write\s+(?:(?:this|that|these|those|it)\s+)?(?:down|out)\b", re.I)
_COMPOSE = re.compile(r"^(?:(?:me|us|him|her|them|up|about|to|for)\b|(?:an?|the|my|our|your|some|another)\s+\S)", re.I)
_PLACE_SURE = (r"(?:(?:this|the|my)\s+)?(?:notepad|note pad|kate|kwrite|gedit|chrome|firefox|edge|discord|slack|libreoffice|writer|outlook|gmail|whatsapp|telegram|"
               r"konsole|terminal|vs ?code)|(?:this|the|my)\s+(?:document|doc|text (?:box|field|area|editor)|search (?:box|bar)|box|field)")
_PLACE_MAYBE = r"(?:(?:this|the|my)\s+)?(?:word|docs|sheets|slides|code|teams|mail|canvas|x|twitter|reddit|youtube|chatgpt|claude|browser|chat|note|file|window|app|page|tab|here|there)"
_PLACE = rf"(?:(?:{_PLACE_SURE})\b(?:\s*[,.:;!?]+\s*|\s+|$)|(?:{_PLACE_MAYBE})\b(?:\s*[,.:;!?]+\s*|\s*$))"
_PLACE_LEAD = re.compile(rf"^{_PLACE}", re.I)
_PLACE_LEAD_PREP = re.compile(rf"^(?:in|into|inside|on|onto)\s+{_PLACE}", re.I)
_VERB_TOOK_IN = re.compile(r"\bin[\s,.:;!?]*$", re.I)
_TIDY = re.compile(r"^[\"'\u201c\u201d:,\s]+|[\"'\u201c\u201d.,!?\s]+$")


def type_target(clause: str):
    """(text to type, app to type it in or "") for a clause that opens "type ...", else None. The place (an app name said right after the verb,
    or after a pause) is cut off the text; a word that is also an app name stays in the text unless a pause follows it."""
    text = str(clause or "").strip()
    pre = _TYPE_OPEN.match(text)
    if not pre:
        return None
    if not (_DICTATE_TYPE.match(text) or (_DICTATE_WRITE.match(text) and (_WRITE_IT_DOWN.match(text) or not _COMPOSE.match(text[pre.end():].strip())))):
        return None
    rest, place = text[pre.end():], ""
    found = (_PLACE_LEAD if _VERB_TOOK_IN.search(pre.group(0)) else _PLACE_LEAD_PREP).match(rest)
    if found:
        place = re.sub(r"^(?:in|into|inside|on|onto)\s+|^(?:this|the|my)\s+", "", found.group(0).strip(" ,.:;!?"), flags=re.I).strip()
        rest = rest[found.end():]
    payload = _TIDY.sub("", rest)
    return (payload, place) if payload else None
