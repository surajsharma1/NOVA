"""Calendar, tasks and contacts for Google and Microsoft accounts, through their official APIs (Google Calendar / Tasks / People, Microsoft Graph).
Everything is normalised so the UI never needs to know which account a row came from. Pure logic: the network goes through MailService.request."""
import re
from datetime import datetime, timedelta, timezone
from urllib.parse import quote, urlencode

from core.mail_oauth import MailError, provider

GCAL = "https://www.googleapis.com/calendar/v3/calendars/primary/events"
GTASKS = "https://tasks.googleapis.com/tasks/v1/lists/@default/tasks"
GPEOPLE = "https://people.googleapis.com/v1/people/me/connections"
GRAPH = "https://graph.microsoft.com/v1.0"
MAX_RANGE_DAYS, MAX_TITLE, MAX_ITEMS = 400, 300, 100
_ID = re.compile(r"[A-Za-z0-9_=\-]{1,200}\Z")


def qs(params: dict) -> str:
    return urlencode(params, quote_via=lambda s, safe, enc, err: quote(s, safe="$,/()'@"))


def check_id(value) -> str:
    if not isinstance(value, str) or not _ID.match(value):
        raise MailError("That item isn't valid")
    return value


def when(value) -> datetime:
    """An ISO time as an aware UTC datetime (a time with no zone counts as UTC)."""
    try:
        d = datetime.fromisoformat(str(value).strip().replace("Z", "+00:00"))
    except ValueError:
        raise MailError("That date or time isn't valid") from None
    return (d if d.tzinfo else d.replace(tzinfo=timezone.utc)).astimezone(timezone.utc)


def zulu(d: datetime) -> str:
    return d.strftime("%Y-%m-%dT%H:%M:%SZ")


def title_of(value, what="title") -> str:
    t = " ".join(str(value or "").split())
    if not t or len(t) > MAX_TITLE or not t.isprintable():
        raise MailError(f"Give it a {what} (up to {MAX_TITLE} characters)")
    return t


class Workspace:
    def __init__(self, mail):
        self._m = mail

    def _call(self, name, method, url, body=None, headers=None) -> dict:
        provider(name)
        return self._m.request(name, method, url, body, headers)

    # ---- calendar
    def events(self, name: str, start: str, end: str) -> list:
        a, b = when(start), when(end)
        if not a < b or b - a > timedelta(days=MAX_RANGE_DAYS):
            raise MailError("Choose a shorter, valid date range")
        if name == "google":
            data = self._call(name, "GET", f"{GCAL}?" + qs({"timeMin": zulu(a), "timeMax": zulu(b), "singleEvents": "true", "orderBy": "startTime", "maxResults": MAX_ITEMS}))
            return [self._g_event(e) for e in data.get("items", [])]
        url = f"{GRAPH}/me/calendarView?" + qs({"startDateTime": zulu(a), "endDateTime": zulu(b), "$orderby": "start/dateTime", "$top": MAX_ITEMS,
                                                 "$select": "id,subject,start,end,isAllDay,location"})
        data = self._call(name, "GET", url, headers={"Prefer": 'outlook.timezone="UTC"'})
        return [self._ms_event(e) for e in data.get("value", [])]

    @staticmethod
    def _g_event(e: dict) -> dict:
        s, f = e.get("start") or {}, e.get("end") or {}
        return {"id": e.get("id", ""), "title": e.get("summary") or "(no title)", "start": s.get("dateTime") or s.get("date", ""),
                "end": f.get("dateTime") or f.get("date", ""), "allDay": "date" in s and "dateTime" not in s, "location": e.get("location", "")}

    @staticmethod
    def _ms_event(e: dict) -> dict:
        all_day = bool(e.get("isAllDay"))
        cut = (lambda t: t[:10]) if all_day else (lambda t: t[:19] + "Z" if t else "")
        return {"id": e.get("id", ""), "title": e.get("subject") or "(no title)", "start": cut((e.get("start") or {}).get("dateTime", "")),
                "end": cut((e.get("end") or {}).get("dateTime", "")), "allDay": all_day, "location": (e.get("location") or {}).get("displayName", "")}

    def create_event(self, name: str, title: str, start: str, end: str, location: str = "") -> None:
        title, a, b = title_of(title), when(start), when(end)
        if not a < b:
            raise MailError("The event must end after it starts")
        location = " ".join(str(location or "").split())[:200]
        if name == "google":
            body = {"summary": title, "start": {"dateTime": zulu(a)}, "end": {"dateTime": zulu(b)}}
            if location:
                body["location"] = location
            self._call(name, "POST", GCAL, body)
        else:
            body = {"subject": title, "start": {"dateTime": zulu(a)[:-1], "timeZone": "UTC"}, "end": {"dateTime": zulu(b)[:-1], "timeZone": "UTC"}}
            if location:
                body["location"] = {"displayName": location}
            self._call(name, "POST", f"{GRAPH}/me/events", body)

    def delete_event(self, name: str, event_id: str) -> None:
        eid = check_id(event_id)
        self._call(name, "DELETE", f"{GCAL}/{eid}" if name == "google" else f"{GRAPH}/me/events/{eid}")

    # ---- tasks
    def _todo_list(self, name: str) -> str:
        data = self._call(name, "GET", f"{GRAPH}/me/todo/lists?" + qs({"$filter": "wellknownListName eq 'defaultList'"}))
        items = data.get("value") or []
        if not items:
            raise MailError("I couldn't find your default Microsoft To Do list")
        return check_id(items[0]["id"])

    def tasks(self, name: str) -> list:
        provider(name)
        if name == "google":
            data = self._call(name, "GET", f"{GTASKS}?" + qs({"showCompleted": "false", "maxResults": MAX_ITEMS}))
            return [{"id": t.get("id", ""), "title": t.get("title") or "(untitled)", "done": t.get("status") == "completed", "due": (t.get("due") or "")[:10]} for t in data.get("items", [])]
        data = self._call(name, "GET", f"{GRAPH}/me/todo/lists/{self._todo_list(name)}/tasks?" + qs({"$top": MAX_ITEMS, "$filter": "status ne 'completed'"}))
        return [{"id": t.get("id", ""), "title": t.get("title") or "(untitled)", "done": t.get("status") == "completed",
                 "due": ((t.get("dueDateTime") or {}).get("dateTime") or "")[:10]} for t in data.get("value", [])]

    def add_task(self, name: str, title: str) -> None:
        body = {"title": title_of(title)}
        provider(name)
        self._call(name, "POST", GTASKS if name == "google" else f"{GRAPH}/me/todo/lists/{self._todo_list(name)}/tasks", body)

    def _task_url(self, name: str, task_id: str) -> str:
        tid = check_id(task_id)
        return f"{GTASKS}/{tid}" if name == "google" else f"{GRAPH}/me/todo/lists/{self._todo_list(name)}/tasks/{tid}"

    def complete_task(self, name: str, task_id: str) -> None:
        self._call(name, "PATCH", self._task_url(name, task_id), {"status": "completed"})

    def delete_task(self, name: str, task_id: str) -> None:
        self._call(name, "DELETE", self._task_url(name, task_id))

    # ---- contacts
    def contacts(self, name: str, query: str = "") -> list:
        provider(name)
        if name == "google":
            data = self._call(name, "GET", f"{GPEOPLE}?" + qs({"personFields": "names,emailAddresses,phoneNumbers", "pageSize": 200}))
            rows = [{"id": p.get("resourceName", ""), "name": ((p.get("names") or [{}])[0]).get("displayName", ""), "email": ((p.get("emailAddresses") or [{}])[0]).get("value", ""),
                     "phone": ((p.get("phoneNumbers") or [{}])[0]).get("value", "")} for p in data.get("connections", [])]
        else:
            data = self._call(name, "GET", f"{GRAPH}/me/contacts?" + qs({"$top": 200, "$select": "id,displayName,emailAddresses,mobilePhone"}))
            rows = [{"id": c.get("id", ""), "name": c.get("displayName", ""), "email": ((c.get("emailAddresses") or [{}])[0]).get("address", ""), "phone": c.get("mobilePhone") or ""}
                    for c in data.get("value", [])]
        q = " ".join(str(query or "").lower().split())[:100]
        return [r for r in rows if r["name"] or r["email"] if not q or q in f"{r['name']} {r['email']} {r['phone']}".lower()]
