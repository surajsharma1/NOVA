"""A spoken date and time ("tomorrow at 3pm", "friday 14:30", an ISO time) as a timezone-aware datetime. Only what a person actually says: anything else is refused."""
import re
from datetime import datetime, timedelta

_DAYS = {"monday": 0, "tuesday": 1, "wednesday": 2, "thursday": 3, "friday": 4, "saturday": 5, "sunday": 6}
_CLOCK = re.compile(r"\b(?:at\s+)?(?P<h>\d{1,2})(?::(?P<m>\d{2}))?\s*(?P<ap>a\.?m\.?|p\.?m\.?)?(?=\s|$)")
_WORD_TIMES = {"noon": (12, 0), "midday": (12, 0), "midnight": (0, 0), "morning": (9, 0), "afternoon": (14, 0), "evening": (18, 0)}


def parse_when(text: str, now: datetime, default_day: datetime = None):
    """The moment `text` names, or None. `now` is an aware local datetime; a bare weekday means its next occurrence.
    `default_day`: the day to use when only a time is given ("4pm")."""
    raw = " ".join(str(text or "").lower().replace(",", " ").split())
    if not raw:
        return None
    try:
        d = datetime.fromisoformat(raw.replace("z", "+00:00"))
        return d if d.tzinfo else d.replace(tzinfo=now.tzinfo)
    except ValueError:
        pass
    day, rest = _day(raw, now)
    if day is None:
        day, rest = (default_day, raw) if default_day is not None else (None, raw)
    if day is None:
        return None
    clock = _clock(rest)
    if clock is None:
        return None
    return day.replace(hour=clock[0], minute=clock[1], second=0, microsecond=0)


def _day(raw: str, now: datetime):
    words = raw.split()
    if "today" in words or "tonight" in words:
        return now, " ".join(w for w in words if w not in ("today", "tonight"))
    if "tomorrow" in words:
        return now + timedelta(days=1), " ".join(w for w in words if w != "tomorrow")
    for w in words:
        if w in _DAYS:
            ahead = (_DAYS[w] - now.weekday()) % 7 or 7
            return now + timedelta(days=ahead), " ".join(x for x in words if x not in (w, "next", "on", "this"))
    return None, raw


def _clock(rest: str):
    for word, hm in _WORD_TIMES.items():
        if re.search(rf"\b{word}\b", rest):
            return hm
    m = _CLOCK.search(rest)
    if not m:
        return None
    hour, minute, ap = int(m.group("h")), int(m.group("m") or 0), (m.group("ap") or "").replace(".", "")
    if minute > 59 or hour > 23 or (ap and not 1 <= hour <= 12):
        return None
    if not ap and 1 <= hour <= 6:
        ap = "pm"                                      # "at 3" means the afternoon
    if ap == "pm" and hour < 12:
        hour += 12
    if ap == "am" and hour == 12:
        hour = 0
    return hour, minute
