"""Calendar, mail and tasks as short spoken sentences ("You have 2 events today: Standup at 9:00 AM, and Lunch at 12:30 PM."). Reads only what the signed-in
accounts allow (see core.mail / core.workspace); if one account fails the other's answer is still given."""
from datetime import datetime, time as dtime, timedelta, timezone

from core.mail_oauth import MailError

NO_ACCOUNT = "Sign in to Google or Microsoft on the Mail page first."
_NUM = {1: "one", 2: "two", 3: "three"}


def _zulu(d: datetime) -> str:
    return d.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _plural(n: int, one: str, many: str) -> str:
    return f"{_NUM.get(n, n) if n == 1 else n} {one if n == 1 else many}"


def _name(sender: str) -> str:
    return (sender.split("<")[0].strip().strip('"') or sender.strip("<> ")).strip()


class Office:
    def __init__(self, mail, workspace, now=lambda: datetime.now(timezone.utc), tz=None):
        self._mail, self._ws, self._now, self._tz = mail, workspace, now, tz

    def _accounts(self) -> list:
        names = [s["id"] for s in self._mail.status() if s.get("connected")]
        return sorted(names, key=lambda n: n != "google")                       # Google first

    def _local(self, d: datetime) -> datetime:
        return d.astimezone(self._tz)

    def _midnight(self, day) -> datetime:
        return datetime.combine(day, dtime.min, tzinfo=self._tz) if self._tz else datetime.combine(day, dtime.min).astimezone()

    def _each(self, fn):
        """(results of fn(account) joined, error messages) over every signed-in account."""
        rows, errors = [], []
        for name in self._accounts():
            try:
                rows.extend(fn(name))
            except MailError as e:
                errors.append(str(e))
        return rows, errors

    @staticmethod
    def _tail(errors: list) -> str:
        return (" " + " ".join(f"{e.rstrip('.')}." for e in errors)) if errors else ""

    # ---- calendar
    def agenda(self, day: str = "today") -> str:
        if not self._accounts():
            return NO_ACCOUNT
        now = self._local(self._now())
        today = now.date()
        midnight = lambda days: self._midnight(today + timedelta(days=days))          # each boundary is its own local midnight: a day can be 23 or 25 hours long
        if day == "next":
            start, end, label = now, now + timedelta(days=7), ""
        elif day == "week":
            start, end, label = midnight(0), midnight(7), "this week"
        else:
            offset = 1 if day == "tomorrow" else 0
            start, end, label = midnight(offset), midnight(offset + 1), "tomorrow" if offset else "today"
        events, errors = self._each(lambda n: self._ws.events(n, _zulu(start), _zulu(end)))
        if not events and errors:
            return " ".join(f"{e.rstrip('.')}." for e in errors)
        parsed = sorted(((self._when(e), e) for e in events), key=lambda p: p[0])
        if day == "next":
            parsed = [p for p in parsed if p[0] >= now]
            if not parsed:
                return "You have nothing scheduled in the next week." + self._tail(errors)
            when, e = parsed[0]
            return f"Your next event is {e['title']} at {self._clock(when, e)} on {when.strftime('%A')}." + self._tail(errors)
        if not parsed:
            return f"Your calendar is clear {label}." + self._tail(errors)
        shown = [f"{e['title']} {self._clock(w, e)}" if e["allDay"] else f"{e['title']} at {self._clock(w, e)}" for w, e in parsed[:5]]
        text = shown[0] if len(shown) == 1 else ", ".join(shown[:-1]) + ", and " + shown[-1]
        more = f" and {len(parsed) - 5} more" if len(parsed) > 5 else ""
        return f"You have {_plural(len(parsed), 'event', 'events')} {label}: {text}{more}." + self._tail(errors)

    def _when(self, e: dict) -> datetime:
        raw = e["start"]
        d = datetime.fromisoformat(raw.replace("Z", "+00:00")) if "T" in raw else datetime.fromisoformat(raw + "T00:00:00+00:00")
        if "T" not in raw:
            return d.replace(tzinfo=self._local(self._now()).tzinfo)
        return self._local(d)

    @staticmethod
    def _clock(when: datetime, e: dict) -> str:
        return "all day" if e["allDay"] else when.strftime("%I:%M %p").lstrip("0")

    # ---- mail
    _UNITS = {"d": "day", "m": "month", "y": "year"}

    @classmethod
    def _period(cls, since: str) -> str:
        """"3m" -> " in the last 3 months"."""
        if not since:
            return ""
        n, unit = int(since[:-1]), cls._UNITS[since[-1]]
        return f" in the last {unit}" if n == 1 else f" in the last {n} {unit}s"

    def _cutoff(self, since: str):
        days = {"d": 1, "m": 30, "y": 365}[since[-1]] * int(since[:-1])
        return self._now() - timedelta(days=days)

    def unread(self, since: str = "") -> str:
        """Every unread email (not just the newest page), optionally only those newer than `since` ("7d", "3m", "1y")."""
        if not self._accounts():
            return NO_ACCOUNT
        more = []

        def fetch(name):
            query = ("is:unread" + (f" newer_than:{since}" if since else "")) if name == "google" else ""       # Gmail searches; other accounts are filtered below
            page = self._mail.list(name, query)
            if page.get("next"):
                more.append(name)
            rows = [m for m in page.get("messages", []) if m.get("unread")]
            if since and name != "google":
                cutoff = self._cutoff(since)
                rows = [m for m in rows if m.get("date") and datetime.fromisoformat(m["date"].replace("Z", "+00:00")) >= cutoff]
            return rows

        rows, errors = self._each(fetch)
        when = self._period(since)
        if not rows:
            return (f"You have no unread emails{when}." + self._tail(errors)) if not errors else " ".join(f"{e.rstrip('.')}." for e in errors)
        n = len(rows)
        how_many = f"more than {n} unread emails" if more else _plural(n, "unread email", "unread emails")
        return f"You have {how_many}{when}. The latest is from {_name(rows[0]['from'])}: {rows[0]['subject']}." + self._tail(errors)

    # ---- tasks
    def tasks(self) -> str:
        if not self._accounts():
            return NO_ACCOUNT
        rows, errors = self._each(lambda n: [t for t in self._ws.tasks(n) if not t.get("done")])
        if not rows:
            return ("Your task list is empty." + self._tail(errors)) if not errors else " ".join(f"{e.rstrip('.')}." for e in errors)
        names = [t["title"] for t in rows[:3]]
        text = names[0] if len(names) == 1 else ", ".join(names[:-1]) + ", and " + names[-1]
        return f"You have {_plural(len(rows), 'task', 'tasks')}. First: {text}." if len(rows) > 1 else f"You have one task: {text}." + self._tail(errors)

    def add_task(self, title: str) -> str:
        accounts = self._accounts()
        if not accounts:
            return NO_ACCOUNT
        self._ws.add_task(accounts[0], title)
        return f"Added {title} to your tasks."
