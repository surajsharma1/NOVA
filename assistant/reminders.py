"""Spoken reminders: "remind me in 10 minutes to call mom", "remind me at 5 pm to submit the report", "remind me tomorrow at 9 to call the bank".
Stored in NOVA's database, so they survive a restart; each fires exactly once."""
import re
from datetime import datetime, time as dtime, timedelta, timezone

from assistant.calc import words_to_digits

MAX_WHAT, MAX_AHEAD = 300, timedelta(days=365)
_ARTICLE = {"an": "1", "a": "1"}
_UNITS = {"minute": 1, "minutes": 1, "min": 1, "mins": 1, "hour": 60, "hours": 60, "hr": 60, "hrs": 60, "day": 1440, "days": 1440}
_REL = re.compile(r"\bin\s+(?:(?P<half>half an hour)|(?P<n>\d+|an|a)\s+(?P<u>minutes?|mins?|hours?|hrs?|days?))\b", re.I)
_CLOCK = re.compile(r"\b(?:at\s+)?(?P<h>\d{1,2})(?::(?P<m>\d{2}))?\s*(?P<ap>a\.?m\.?|p\.?m\.?)?\b", re.I)
_AT = re.compile(r"\bat\s+(?P<h>\d{1,2})(?::(?P<m>\d{2}))?\s*(?P<ap>a\.?m\.?|p\.?m\.?)?(?=\W|$)", re.I)
_TOMORROW = re.compile(r"\btomorrow\b", re.I)
_LEAD = re.compile(r"^\s*(?:please\s+|hey nova[, ]*)?remind me\s*(?:to\s+|that\s+|about\s+)?", re.I)


def _local_to_utc(day, t, tz_given: bool, tz) -> datetime:
    """A wall-clock time on `day` as UTC. Without a given zone the system's own rules apply, so daylight-saving changes are respected."""
    naive = datetime.combine(day, t)
    return (naive.replace(tzinfo=tz) if tz_given else naive.astimezone()).astimezone(timezone.utc)


def parse_reminder(text: str, now: datetime, tz=None):
    """(when as an aware UTC datetime, what to remind) or None when the time or the thing is missing."""
    tz_given = tz is not None
    tz = tz or now.astimezone().tzinfo
    t = words_to_digits(str(text or "").strip().rstrip(".!?"))
    if not _LEAD.match(t):
        return None
    rest, due = _LEAD.sub("", t, count=1), None
    local = now.astimezone(tz)
    if (m := _REL.search(rest)):
        minutes = 30 if m.group("half") else (int(_ARTICLE.get(m.group("n").lower(), m.group("n"))) * _UNITS[m.group("u").lower()])
        due, rest = now + timedelta(minutes=minutes), rest[:m.start()] + " " + rest[m.end():]
    else:
        tomorrow = bool(_TOMORROW.search(rest))
        rest = _TOMORROW.sub(" ", rest)
        if (m := _AT.search(rest)):
            hour, minute, ap = int(m.group("h")), int(m.group("m") or 0), (m.group("ap") or "").lower().replace(".", "")
            if ap == "pm" and hour < 12:
                hour += 12
            elif ap == "am" and hour == 12:
                hour = 0
            if hour > 23 or minute > 59:
                return None
            today = local.date()
            if ap or hour > 12 or hour == 0:
                hours = [hour]
            elif tomorrow:
                hours = [hour + 12 if hour <= 6 else hour % 12 if hour == 12 else hour]            # "tomorrow at 3" is the afternoon, "tomorrow at 9" the morning
            else:
                hours = sorted({hour % 12, hour % 12 + 12})                                        # a bare "5" is the next 5 o'clock, am or pm
            at = lambda d, h: _local_to_utc(d, dtime(h, minute), tz_given, tz)
            day = today + timedelta(days=1 if tomorrow else 0)
            due = next((c for c in (at(day, h) for h in hours) if c > now), None)
            if due is None:
                due = at(day + timedelta(days=1), hours[0])
            rest = rest[:m.start()] + " " + rest[m.end():]
        elif tomorrow:
            due = _local_to_utc(local.date() + timedelta(days=1), dtime(9, 0), tz_given, tz)
    what = re.sub(r"\s+", " ", re.sub(r"^\W*(?:to|that|about)\b\s*", "", rest.strip(" ,."), flags=re.I)).strip(" ,.")
    if due is None or not what or due - now > MAX_AHEAD:
        return None
    return due, what[:MAX_WHAT]


class Reminders:
    def __init__(self, db):
        self._db = db
        db.execute("CREATE TABLE IF NOT EXISTS reminders(id INTEGER PRIMARY KEY, due TEXT NOT NULL, what TEXT NOT NULL, done INTEGER NOT NULL DEFAULT 0)")

    @staticmethod
    def _iso(d: datetime) -> str:
        return d.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    def add(self, due: datetime, what: str) -> int:
        return self._db.execute("INSERT INTO reminders(due, what) VALUES (?, ?)", (self._iso(due), str(what)[:MAX_WHAT]))

    def due(self, now: datetime) -> list:
        """What is due now, oldest first; each is returned exactly once."""
        rows = self._db.execute_returning("UPDATE reminders SET done=1 WHERE done=0 AND due<=? RETURNING id, due, what", (self._iso(now),))     # claimed in ONE step
        return [r["what"] for r in sorted(rows, key=lambda r: (r["due"], r["id"]))]

    def upcoming(self, now: datetime) -> list:
        return self._db.query("SELECT id, due, what FROM reminders WHERE done=0 AND due>? ORDER BY due, id", (self._iso(now),))
