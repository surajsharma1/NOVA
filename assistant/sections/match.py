"""Words for NOVA's sections: matching a spoken name to a real item ("the budget note", "web"), and short spoken phrasing."""
import re
from dataclasses import dataclass
from difflib import SequenceMatcher

FUZZY_MIN, FUZZY_GAP = 0.72, 0.08
MAX_NAMED = 4
SPOKEN_LIMIT = 190


def norm(text) -> str:
    """Lower case, letters and digits only, single spaces: "Web-App #2" -> "web app 2"."""
    return " ".join(re.sub(r"[\W_]+", " ", str(text or "").casefold()).split())


@dataclass(frozen=True)
class Picked:
    item: object = None
    options: tuple = ()             # several equally good matches: the caller asks "which one?"


def pick(query: str, items, label) -> Picked:
    """The item whose `label(item)` is the best match for `query`: exact, then contained, then spelled alike. Two equally good matches are
    returned as `options` (never a guess); nothing close returns an empty Picked."""
    q = norm(query)
    named = [(norm(label(i)), i) for i in items]
    if not q or not named:
        return Picked()
    for tier in (_exact, _contained, _fuzzy):
        found = tier(q, named)
        if found:
            return Picked(found[0]) if len(found) == 1 else Picked(options=tuple(found))
    return Picked()


def _exact(q, named) -> list:
    return [i for n, i in named if n == q]


def _contained(q, named) -> list:
    words = q.split()
    hits = [(n, i) for n, i in named if q in n or all(w in n.split() for w in words)]
    if len(hits) > 1:
        starts = [i for n, i in hits if n.startswith(q)]
        if len(starts) == 1:
            return starts
    return [i for _, i in hits]


def _fuzzy(q, named) -> list:
    scored = sorted(((SequenceMatcher(None, q, n).ratio(), i) for n, i in named), key=lambda s: -s[0])
    if not scored or scored[0][0] < FUZZY_MIN:
        return []
    top = [i for s, i in scored if scored[0][0] - s < FUZZY_GAP]
    return top


def which_one(options, label, noun: str = "one") -> str:
    """"Which one: A, B or C?" — the question for an ambiguous name."""
    names = [str(label(o)) or "untitled" for o in options]
    return f"Which {noun} did you mean: {join_names(names[:MAX_NAMED])}{', or more' if len(names) > MAX_NAMED else ''}?"


def join_names(names) -> str:
    names = [str(n) for n in names]
    if len(names) <= 1:
        return "".join(names)
    return ", ".join(names[:-1]) + " and " + names[-1]


def count(n: int, one: str, many: str = "") -> str:
    """"1 note", "12 notes"."""
    return f"{n} {one if n == 1 else (many or one + 's')}"


def brief(text: str, limit: int = SPOKEN_LIMIT) -> str:
    """Something short enough to say aloud: whitespace collapsed, cut at a sentence or word end."""
    text = " ".join(str(text or "").split())
    if len(text) <= limit:
        return text
    cut = text[:limit]
    stop = max(cut.rfind(". "), cut.rfind("? "), cut.rfind("! "))
    if stop >= limit // 2:
        return cut[:stop + 1]
    return cut.rsplit(" ", 1)[0].rstrip(",;:") + "…"


def snippet(text: str, limit: int) -> str:
    text = " ".join(str(text or "").split())
    return text if len(text) <= limit else text[:limit].rsplit(" ", 1)[0] + "…"


def minutes(seconds) -> str:
    """"45 seconds", "1 minute", "12 minutes", "1 hour 5 minutes"."""
    s = max(0, int(seconds or 0))
    if s < 60:
        return count(s, "second")
    m = s // 60
    if m < 60:
        return count(m, "minute")
    h, rest = divmod(m, 60)
    return count(h, "hour") + (f" {count(rest, 'minute')}" if rest else "")
