"""Calendar for Google and Microsoft accounts: calendars list, events (list/get/create/edit/delete with recurring scope), quick add, search and RSVP.
Everything is normalised so the UI never needs to know which account a row came from. Pure logic: the network goes through MailService.request."""
import re
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from urllib.parse import quote
from zoneinfo import ZoneInfo

from core.mail_oauth import MailError, provider
from core.workspace import GRAPH, MAX_RANGE_DAYS, check_id, qs, title_of, when, zulu

GBASE = "https://www.googleapis.com/calendar/v3"
MAX_CALENDARS, MAX_ATTENDEES, MAX_REMINDERS, MAX_REMIND_MIN = 20, 100, 5, 40320
MAX_DESC, MAX_LOCATION, MAX_QUERY, PER_CALENDAR = 8000, 200, 200, 250
FREQS = ("daily", "weekly", "monthly", "yearly")
WEEKDAYS = ("MO", "TU", "WE", "TH", "FR", "SA", "SU")
RESPONSES = {"accepted": "accepted", "declined": "declined", "tentative": "tentative"}
_CAL_ID = re.compile(r"[A-Za-z0-9_.@#=\-]{1,200}\Z")
_EMAIL = re.compile(r"[^@\s,;<>]{1,64}@[^@\s,;<>]{1,190}\.[^@\s,;<>]{2,}\Z")
_DAY = re.compile(r"\d{4}-\d{2}-\d{2}\Z")
MS_SELECT = ("id,subject,start,end,isAllDay,location,bodyPreview,attendees,isOnlineMeeting,onlineMeeting,type,seriesMasterId,"
             "responseStatus,reminderMinutesBeforeStart,isReminderOn,webLink,organizer,isCancelled")


def check_cal_id(value) -> str:
    if not isinstance(value, str) or not _CAL_ID.match(value):
        raise MailError("That calendar isn't valid")
    return value


def _cal(value) -> str:
    return quote(check_cal_id(value or "primary"), safe="")


def _text(value, limit: int, multiline=False) -> str:
    s = str(value or "")
    s = "\n".join(" ".join(line.split()) for line in s.splitlines()).strip() if multiline else " ".join(s.split())
    return s[:limit]


def _day(value) -> date:
    s = str(value or "")[:10]
    if not _DAY.match(s):
        raise MailError("That date isn't valid")
    try:
        return date.fromisoformat(s)
    except ValueError:
        raise MailError("That date isn't valid") from None


def check_tz(value) -> str:
    name = str(value or "UTC").strip() or "UTC"
    try:
        ZoneInfo(name)
    except Exception:  # noqa: BLE001 - unknown / malformed zone names of every kind
        raise MailError("That time zone isn't valid") from None
    return name


def _emails(value) -> list:
    if value in (None, ""):
        return []
    if not isinstance(value, list) or len(value) > MAX_ATTENDEES:
        raise MailError(f"Add up to {MAX_ATTENDEES} guests")
    out = []
    for v in value:
        e = str((v.get("email") if isinstance(v, dict) else v) or "").strip().lower()
        if not _EMAIL.match(e):
            raise MailError(f"'{e[:60]}' isn't a valid email address")
        if e not in out:
            out.append(e)
    return out


def _reminders(value) -> list:
    if not isinstance(value, list) or len(value) > MAX_REMINDERS:
        raise MailError(f"Use up to {MAX_REMINDERS} reminders")
    out = []
    for m in value:
        if isinstance(m, bool) or not isinstance(m, int) or not 0 <= m <= MAX_REMIND_MIN:
            raise MailError("A reminder must be 0 to 40320 minutes before")
        out.append(m)
    return out


def _repeat(value, all_day: bool) -> dict:
    """Validate a repeat rule {freq, interval?, days?, until?|count?} into its parts."""
    if not isinstance(value, dict) or value.get("freq") not in FREQS:
        raise MailError("Choose daily, weekly, monthly or yearly")
    interval = value.get("interval", 1)
    if isinstance(interval, bool) or not isinstance(interval, int) or not 1 <= interval <= 99:
        raise MailError("Repeat every 1 to 99")
    days = value.get("days") or []
    if not isinstance(days, list) or any(d not in WEEKDAYS for d in days):
        raise MailError("Those weekdays aren't valid")
    count, until = value.get("count"), str(value.get("until") or "")
    if count is not None and (isinstance(count, bool) or not isinstance(count, int) or not 1 <= count <= 999):
        raise MailError("Repeat 1 to 999 times")
    return {"freq": value["freq"], "interval": interval, "days": list(dict.fromkeys(days)), "count": count, "until": _day(until) if until else None, "all_day": all_day}


def _rrule(r: dict) -> str:
    parts = [f"FREQ={r['freq'].upper()}"]
    if r["interval"] > 1:
        parts.append(f"INTERVAL={r['interval']}")
    if r["freq"] == "weekly" and r["days"]:
        parts.append("BYDAY=" + ",".join(r["days"]))
    if r["count"]:
        parts.append(f"COUNT={r['count']}")
    elif r["until"]:
        parts.append("UNTIL=" + (r["until"].strftime("%Y%m%d") if r["all_day"] else r["until"].strftime("%Y%m%dT235959Z")))
    return "RRULE:" + ";".join(parts)


def _ms_recurrence(r: dict, start: date) -> dict:
    pattern = {"interval": r["interval"]}
    if r["freq"] == "daily":
        pattern["type"] = "daily"
    elif r["freq"] == "weekly":
        names = {"MO": "monday", "TU": "tuesday", "WE": "wednesday", "TH": "thursday", "FR": "friday", "SA": "saturday", "SU": "sunday"}
        pattern.update(type="weekly", daysOfWeek=[names[d] for d in (r["days"] or [WEEKDAYS[start.weekday()]])])
    elif r["freq"] == "monthly":
        pattern.update(type="absoluteMonthly", dayOfMonth=start.day)
    else:
        pattern.update(type="absoluteYearly", dayOfMonth=start.day, month=start.month)
    rng = {"startDate": start.isoformat(), "type": "noEnd"}
    if r["count"]:
        rng.update(type="numbered", numberOfOccurrences=r["count"])
    elif r["until"]:
        rng.update(type="endDate", endDate=r["until"].isoformat())
    return {"pattern": pattern, "range": rng}


def _span(fields: dict, tz: str) -> tuple:
    """(start, end, all_day) from the payload; an all-day end is exclusive (like Google's), a timed event is UTC instants."""
    all_day = bool(fields.get("allDay"))
    if all_day:
        a = _day(fields.get("start"))
        b = _day(fields["end"]) if fields.get("end") else a + timedelta(days=1)
        if not a < b:
            raise MailError("The event must end after it starts")
        return a, b, True
    a, b = when(fields.get("start")), when(fields.get("end"))
    if not a < b:
        raise MailError("The event must end after it starts")
    return a, b, False


def _g_time(value, all_day: bool, tz: str) -> dict:
    return {"date": value.isoformat(), "dateTime": None} if all_day else {"dateTime": zulu(value), "timeZone": tz, "date": None}


def _clean(body: dict) -> dict:
    """Drop the null placeholders from a create body (a patch keeps them: null clears a field on Google)."""
    return {k: ({a: b for a, b in v.items() if b is not None} if k in ("start", "end") else v) for k, v in body.items()}


def shift_span(inst_start: str, master_start: str, new_start, new_end, all_day: bool) -> tuple:
    """Apply an edit made on one occurrence to the whole series: move the master by the same offset, keeping the new length."""
    if all_day and len(master_start) == 10:
        delta = new_start - date.fromisoformat(inst_start[:10])
        ms = date.fromisoformat(master_start) + delta
        return ms, ms + (new_end - new_start)
    if not all_day and len(master_start) > 10 and len(inst_start) > 10:
        ms = when(master_start) + (new_start - when(inst_start))
        return ms, ms + (new_end - new_start)
    return new_start, new_end


class Calendar:
    def __init__(self, mail):
        self._m = mail

    def _call(self, name, method, url, body=None, headers=None) -> dict:
        provider(name)
        return self._m.request(name, method, url, body, headers)

    @staticmethod
    def _scope(value) -> str:
        if value not in (None, "", "this", "all"):
            raise MailError("Choose this event or all events")
        return value or "this"

    # ---- calendars
    def calendars(self, name: str) -> list:
        if name == "google":
            data = self._call(name, "GET", f"{GBASE}/users/me/calendarList?" + qs({"maxResults": 100, "minAccessRole": "freeBusyReader"}))
            return [{"id": c.get("id", ""), "name": c.get("summaryOverride") or c.get("summary") or c.get("id", ""), "color": c.get("backgroundColor", "#7c5cff"),
                     "primary": bool(c.get("primary")), "accessRole": c.get("accessRole", "reader"), "timeZone": c.get("timeZone", ""),
                     "selected": c.get("selected", True) is not False, "canWrite": c.get("accessRole") in ("owner", "writer")} for c in data.get("items", [])]
        data = self._call(name, "GET", f"{GRAPH}/me/calendars?" + qs({"$top": 50}))
        return [{"id": c.get("id", ""), "name": c.get("name", ""), "color": c.get("hexColor") or "#0078d4", "primary": bool(c.get("isDefaultCalendar")),
                 "accessRole": "owner" if c.get("canEdit") else "reader", "timeZone": "", "selected": True, "canWrite": bool(c.get("canEdit"))} for c in data.get("value", [])]

    # ---- normalisers
    @staticmethod
    def _g_event(e: dict, cal_id: str = "primary") -> dict:
        s, f = e.get("start") or {}, e.get("end") or {}
        attendees = [{"email": a.get("email", ""), "name": a.get("displayName", ""), "status": a.get("responseStatus", "needsAction"), "self": bool(a.get("self")),
                      "organizer": bool(a.get("organizer")), "optional": bool(a.get("optional"))} for a in e.get("attendees", [])]
        meet = e.get("hangoutLink") or next((p.get("uri", "") for p in (e.get("conferenceData") or {}).get("entryPoints", []) if p.get("entryPointType") == "video"), "")
        rem = e.get("reminders") or {}
        return {"id": e.get("id", ""), "title": e.get("summary") or "(no title)", "start": s.get("dateTime") or s.get("date", ""), "end": f.get("dateTime") or f.get("date", ""),
                "allDay": "date" in s and "dateTime" not in s, "location": e.get("location", ""), "description": e.get("description", ""), "calendarId": cal_id,
                "colorId": e.get("colorId", ""), "meetLink": meet, "htmlLink": e.get("htmlLink", ""), "attendees": attendees,
                "myStatus": next((a["status"] for a in attendees if a["self"]), ""), "recurring": bool(e.get("recurringEventId") or e.get("recurrence")),
                "recurringEventId": e.get("recurringEventId", ""), "reminders": [o.get("minutes", 0) for o in rem.get("overrides", [])] if not rem.get("useDefault", True) else [],
                "remindersDefault": bool(rem.get("useDefault", True)), "organizer": (e.get("organizer") or {}).get("email", ""), "timeZone": s.get("timeZone", ""),
                "status": e.get("status", "confirmed")}

    @staticmethod
    def _ms_event(e: dict, cal_id: str = "primary") -> dict:
        all_day = bool(e.get("isAllDay"))
        cut = (lambda t: t[:10]) if all_day else (lambda t: t[:19] + "Z" if t else "")
        attendees = [{"email": (a.get("emailAddress") or {}).get("address", ""), "name": (a.get("emailAddress") or {}).get("name", ""),
                      "status": {"accepted": "accepted", "declined": "declined", "tentativelyAccepted": "tentative"}.get((a.get("status") or {}).get("response"), "needsAction"),
                      "self": False, "organizer": False, "optional": a.get("type") == "optional"} for a in e.get("attendees", [])]
        mine = {"accepted": "accepted", "declined": "declined", "tentativelyAccepted": "tentative"}.get((e.get("responseStatus") or {}).get("response"), "")
        remind = e.get("reminderMinutesBeforeStart")
        return {"id": e.get("id", ""), "title": e.get("subject") or "(no title)", "start": cut((e.get("start") or {}).get("dateTime", "")),
                "end": cut((e.get("end") or {}).get("dateTime", "")), "allDay": all_day, "location": (e.get("location") or {}).get("displayName", ""),
                "description": e.get("bodyPreview", ""), "calendarId": cal_id, "colorId": "", "meetLink": (e.get("onlineMeeting") or {}).get("joinUrl", ""),
                "htmlLink": e.get("webLink", ""), "attendees": attendees, "myStatus": mine, "recurring": e.get("type") in ("occurrence", "exception", "seriesMaster"),
                "recurringEventId": e.get("seriesMasterId") or "", "reminders": [remind] if e.get("isReminderOn") and isinstance(remind, int) else [],
                "remindersDefault": False, "organizer": ((e.get("organizer") or {}).get("emailAddress") or {}).get("address", ""), "timeZone": "UTC",
                "status": "cancelled" if e.get("isCancelled") else "confirmed"}

    def _norm(self, name: str, raw: dict, cal_id: str = "primary") -> dict:
        return self._g_event(raw, cal_id) if name == "google" else self._ms_event(raw, cal_id)

    @staticmethod
    def _sorted(rows: list) -> list:
        return sorted(rows, key=lambda e: (e["start"][:10], "" if e["allDay"] else "1" + e["start"], e["title"]))

    def _ids(self, value) -> list:
        if value in (None, ""):
            return ["primary"]
        if not isinstance(value, list) or not value or len(value) > MAX_CALENDARS:
            raise MailError("Pick between 1 and 20 calendars")
        return [check_cal_id(v) for v in dict.fromkeys(value)]

    def _fanout(self, ids: list, one) -> list:
        """Run `one(calendar_id)` for each calendar in parallel; a calendar that fails is skipped unless they all fail."""
        def safe(cid):
            try:
                return one(cid), None
            except MailError as e:
                return [], e
        with ThreadPoolExecutor(max_workers=min(6, len(ids))) as pool:
            results = list(pool.map(safe, ids))
        if all(err for _, err in results):
            raise results[0][1]
        return [row for rows, _ in results for row in rows]

    # ---- read
    def events(self, name: str, start: str, end: str, calendar_ids=None) -> list:
        a, b = when(start), when(end)
        if not a < b or b - a > timedelta(days=MAX_RANGE_DAYS):
            raise MailError("Choose a shorter, valid date range")
        provider(name)
        ids = self._ids(calendar_ids)

        def one(cid):
            if name == "google":
                q = qs({"timeMin": zulu(a), "timeMax": zulu(b), "singleEvents": "true", "orderBy": "startTime", "maxResults": PER_CALENDAR})
                data = self._call(name, "GET", f"{GBASE}/calendars/{_cal(cid)}/events?{q}")
                return [self._g_event(e, cid) for e in data.get("items", []) if e.get("status") != "cancelled"]
            base = f"{GRAPH}/me/calendarView?" if cid == "primary" else f"{GRAPH}/me/calendars/{check_id(cid)}/calendarView?"
            q = qs({"startDateTime": zulu(a), "endDateTime": zulu(b), "$orderby": "start/dateTime", "$top": PER_CALENDAR, "$select": MS_SELECT})
            data = self._call(name, "GET", base + q, headers={"Prefer": 'outlook.timezone="UTC"'})
            return [self._ms_event(e, cid) for e in data.get("value", []) if not e.get("isCancelled")]
        return self._sorted(self._fanout(ids, one))

    def get(self, name: str, event_id: str, calendar_id: str = "primary") -> dict:
        eid, cid = check_id(event_id), check_cal_id(calendar_id or "primary")
        if name == "google":
            return self._g_event(self._call(name, "GET", f"{GBASE}/calendars/{_cal(cid)}/events/{eid}"), cid)
        return self._ms_event(self._call(name, "GET", f"{GRAPH}/me/events/{eid}?" + qs({"$select": MS_SELECT}), headers={"Prefer": 'outlook.timezone="UTC"'}), cid)

    def search(self, name: str, query: str, calendar_ids=None, start: str = "", end: str = "") -> list:
        q = _text(query, MAX_QUERY)
        if not q:
            raise MailError("Type something to search for")
        provider(name)
        now = datetime.now(timezone.utc)
        a, b = (when(start), when(end)) if start and end else (now - timedelta(days=90), now + timedelta(days=365))
        if not a < b:
            raise MailError("Choose a valid date range")
        ids = self._ids(calendar_ids)

        def one(cid):
            if name == "google":
                p = qs({"q": q, "timeMin": zulu(a), "timeMax": zulu(b), "singleEvents": "true", "orderBy": "startTime", "maxResults": PER_CALENDAR})
                data = self._call(name, "GET", f"{GBASE}/calendars/{_cal(cid)}/events?{p}")
                return [self._g_event(e, cid) for e in data.get("items", []) if e.get("status") != "cancelled"]
            flt = "contains(subject,'" + q.replace("'", "''") + "')"
            data = self._call(name, "GET", f"{GRAPH}/me/events?" + qs({"$filter": flt, "$top": 50, "$select": MS_SELECT}), headers={"Prefer": 'outlook.timezone="UTC"'})
            return [self._ms_event(e, cid) for e in data.get("value", [])]
        return self._sorted(self._fanout(ids[:1] if name != "google" else ids, one))

    # ---- write
    def create(self, name: str, f: dict) -> dict:
        title, tz = title_of(f.get("title")), check_tz(f.get("timeZone"))
        a, b, all_day = _span(f, tz)
        location, desc = _text(f.get("location"), MAX_LOCATION), _text(f.get("description"), MAX_DESC, True)
        guests = _emails(f.get("attendees"))
        reminders = _reminders(f["reminders"]) if f.get("reminders") is not None else None
        rule = _repeat(f["repeat"], all_day) if f.get("repeat") else None
        meet, cid = bool(f.get("meet")), check_cal_id(f.get("calendarId") or "primary")
        if name == "google":
            body = {"summary": title, "start": _g_time(a, all_day, tz), "end": _g_time(b, all_day, tz)}
            if location:
                body["location"] = location
            if desc:
                body["description"] = desc
            if guests:
                body["attendees"] = [{"email": e} for e in guests]
            if reminders is not None:
                body["reminders"] = {"useDefault": False, "overrides": [{"method": "popup", "minutes": m} for m in reminders]}
            if rule:
                body["recurrence"] = [_rrule(rule)]
            if f.get("colorId"):
                body["colorId"] = self._color(f["colorId"])
            if meet:
                body["conferenceData"] = {"createRequest": {"requestId": uuid.uuid4().hex, "conferenceSolutionKey": {"type": "hangoutsMeet"}}}
            params = {"conferenceDataVersion": 1 if meet else None, "sendUpdates": "all" if guests else None}
            q = qs({k: v for k, v in params.items() if v})
            return self._g_event(self._call(name, "POST", f"{GBASE}/calendars/{_cal(cid)}/events" + (f"?{q}" if q else ""), _clean(body)), cid)
        body = {"subject": title, "isAllDay": all_day, "start": self._ms_time(a, all_day), "end": self._ms_time(b, all_day)}
        if location:
            body["location"] = {"displayName": location}
        if desc:
            body["body"] = {"contentType": "text", "content": desc}
        if guests:
            body["attendees"] = [{"emailAddress": {"address": e}, "type": "required"} for e in guests]
        if reminders is not None:
            body.update(isReminderOn=bool(reminders), reminderMinutesBeforeStart=reminders[0] if reminders else 15)
        if rule:
            body["recurrence"] = _ms_recurrence(rule, a if all_day else a.date())
        if meet:
            body["isOnlineMeeting"] = True
        base = f"{GRAPH}/me/events" if cid == "primary" else f"{GRAPH}/me/calendars/{check_id(cid)}/events"
        return self._ms_event(self._call(name, "POST", base, body), cid)

    @staticmethod
    def _color(value) -> str:
        if str(value) not in {str(i) for i in range(1, 12)}:
            raise MailError("Pick one of the event colours")
        return str(value)

    @staticmethod
    def _ms_time(value, all_day: bool) -> dict:
        return {"dateTime": value.isoformat() + "T00:00:00", "timeZone": "UTC"} if all_day else {"dateTime": zulu(value)[:-1], "timeZone": "UTC"}

    def update(self, name: str, event_id: str, f: dict) -> dict:
        eid, cid, scope = check_id(event_id), check_cal_id(f.get("calendarId") or "primary"), self._scope(f.get("scope"))
        tz = check_tz(f.get("timeZone")) if f.get("timeZone") else "UTC"
        fields = {}
        if "title" in f:
            fields["title"] = title_of(f["title"])
        if "location" in f:
            fields["location"] = _text(f["location"], MAX_LOCATION)
        if "description" in f:
            fields["description"] = _text(f["description"], MAX_DESC, True)
        if "attendees" in f:
            fields["attendees"] = _emails(f["attendees"])
        if "reminders" in f:
            fields["reminders"] = _reminders(f["reminders"])
        if "colorId" in f:
            fields["colorId"] = self._color(f["colorId"]) if f["colorId"] else None
        span = _span(f, tz) if ("start" in f or "end" in f or "allDay" in f) else None
        target = eid
        if scope == "all":
            inst = self.get(name, eid, cid)
            if inst["recurringEventId"]:
                target = check_id(inst["recurringEventId"])
                if span:
                    master = self.get(name, target, cid)
                    a, b = shift_span(inst["start"], master["start"], span[0], span[1], span[2])
                    span = (a, b, span[2])
        send = "all" if fields.get("attendees") or f.get("notify") else None
        if name == "google":
            body = self._g_patch(fields, span, tz)
            meet = bool(f.get("meet"))
            if meet:
                body["conferenceData"] = {"createRequest": {"requestId": uuid.uuid4().hex, "conferenceSolutionKey": {"type": "hangoutsMeet"}}}
            q = qs({k: v for k, v in {"conferenceDataVersion": 1 if meet else None, "sendUpdates": send}.items() if v})
            raw = self._call(name, "PATCH", f"{GBASE}/calendars/{_cal(cid)}/events/{target}" + (f"?{q}" if q else ""), body)
            return self._g_event(raw, cid)
        return self._ms_event(self._call(name, "PATCH", f"{GRAPH}/me/events/{target}", self._ms_patch(fields, span, bool(f.get("meet")))), cid)

    @staticmethod
    def _g_patch(fields: dict, span, tz: str) -> dict:
        body = {}
        for key, field in (("title", "summary"), ("location", "location"), ("description", "description"), ("colorId", "colorId")):
            if key in fields:
                body[field] = fields[key]
        if "attendees" in fields:
            body["attendees"] = [{"email": e} for e in fields["attendees"]]
        if "reminders" in fields:
            body["reminders"] = {"useDefault": False, "overrides": [{"method": "popup", "minutes": m} for m in fields["reminders"]]}
        if span:
            body["start"], body["end"] = _g_time(span[0], span[2], tz), _g_time(span[1], span[2], tz)
        return body

    def _ms_patch(self, fields: dict, span, meet: bool) -> dict:
        body = {}
        if "title" in fields:
            body["subject"] = fields["title"]
        if "location" in fields:
            body["location"] = {"displayName": fields["location"]}
        if "description" in fields:
            body["body"] = {"contentType": "text", "content": fields["description"]}
        if "attendees" in fields:
            body["attendees"] = [{"emailAddress": {"address": e}, "type": "required"} for e in fields["attendees"]]
        if "reminders" in fields:
            body.update(isReminderOn=bool(fields["reminders"]), reminderMinutesBeforeStart=(fields["reminders"] or [15])[0])
        if span:
            body.update(isAllDay=span[2], start=self._ms_time(span[0], span[2]), end=self._ms_time(span[1], span[2]))
        if meet:
            body["isOnlineMeeting"] = True
        return body

    def delete(self, name: str, event_id: str, calendar_id: str = "primary", scope: str = "this", notify: bool = False) -> None:
        eid, cid, scope = check_id(event_id), check_cal_id(calendar_id or "primary"), self._scope(scope)
        if scope == "all":
            master = self.get(name, eid, cid)["recurringEventId"]
            eid = check_id(master) if master else eid
        if name == "google":
            q = qs({"sendUpdates": "all"}) if notify else ""
            self._call(name, "DELETE", f"{GBASE}/calendars/{_cal(cid)}/events/{eid}" + (f"?{q}" if q else ""))
        else:
            self._call(name, "DELETE", f"{GRAPH}/me/events/{eid}")

    def quick_add(self, name: str, text: str, calendar_id: str = "primary") -> dict:
        t = _text(text, 500)
        if not t:
            raise MailError("Type what to add, like 'Lunch with Priya tomorrow 1pm'")
        provider(name)
        if name != "google":
            raise MailError("Quick add works with Google Calendar")
        cid = check_cal_id(calendar_id or "primary")
        return self._g_event(self._call(name, "POST", f"{GBASE}/calendars/{_cal(cid)}/events/quickAdd?" + qs({"text": t})), cid)

    def respond(self, name: str, event_id: str, response: str, calendar_id: str = "primary") -> dict:
        eid, cid = check_id(event_id), check_cal_id(calendar_id or "primary")
        if response not in RESPONSES:
            raise MailError("Choose yes, maybe or no")
        provider(name)
        if name == "google":
            raw = self._call(name, "GET", f"{GBASE}/calendars/{_cal(cid)}/events/{eid}")
            people = raw.get("attendees") or []
            if not any(a.get("self") for a in people):
                raise MailError("You're not on this event's guest list")
            patched = [{**a, "responseStatus": RESPONSES[response]} if a.get("self") else a for a in people]
            return self._g_event(self._call(name, "PATCH", f"{GBASE}/calendars/{_cal(cid)}/events/{eid}?" + qs({"sendUpdates": "all"}), {"attendees": patched}), cid)
        verb = {"accepted": "accept", "declined": "decline", "tentative": "tentativelyAccept"}[response]
        self._call(name, "POST", f"{GRAPH}/me/events/{eid}/{verb}", {"sendResponse": True})
        return self.get(name, eid, cid)
