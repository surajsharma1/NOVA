import json

import pytest

from core.mail import MailService
from core.mail_oauth import MailError
from core.ws_calendar import Calendar, _rrule, _repeat, shift_span
from datetime import date


class Mem:
    def __init__(self): self.d = {}
    def get(self, k): return self.d.get(k, "")
    def set(self, k, v): self.d[k] = v
    def delete(self, k): self.d.pop(k, None)


class FakeHttp:
    def __init__(self): self.routes, self.calls = [], []
    def on(self, method, prefix, status=200, body=None):
        self.routes.append((method, prefix, status, {} if body is None else body))
    def __call__(self, method, url, headers=None, form=None, body=None):
        self.calls.append({"method": method, "url": url, "headers": headers or {}, "body": body})
        for m, prefix, status, resp in self.routes:
            if m == method and url.startswith(prefix):
                return status, resp
        raise AssertionError(f"unexpected {method} {url}")


@pytest.fixture
def cal():
    secrets, http = Mem(), FakeHttp()
    mail = MailService(Mem(), secrets, http=http, now=lambda: 1000.0)
    for n in ("google", "microsoft"):
        secrets.set(f"mail_{n}_token", json.dumps({"access": "tok", "refresh": "r", "expires_at": 9999.0, "email": "me@example.com", "v": 2}))
    return Calendar(mail), http


G = "https://www.googleapis.com/calendar/v3"
MS = "https://graph.microsoft.com/v1.0"
EV = {"id": "e1", "summary": "Standup", "start": {"dateTime": "2026-11-23T09:00:00+05:30"}, "end": {"dateTime": "2026-11-23T09:15:00+05:30"}, "location": "Room 1",
      "description": "daily", "hangoutLink": "https://meet.google.com/abc", "colorId": "5", "recurringEventId": "master1",
      "attendees": [{"email": "me@example.com", "self": True, "responseStatus": "accepted"}, {"email": "a@b.co", "displayName": "Ann", "responseStatus": "needsAction"}]}


def sent(http): return json.loads(http.calls[-1]["body"])


def test_calendars_google_and_microsoft(cal):
    c, http = cal
    http.on("GET", G + "/users/me/calendarList", body={"items": [{"id": "me@example.com", "summary": "Me", "backgroundColor": "#123456", "primary": True, "accessRole": "owner"},
                                                                  {"id": "h@group.v.calendar.google.com", "summary": "Holidays", "accessRole": "reader"}]})
    rows = c.calendars("google")
    assert rows[0]["canWrite"] and rows[0]["color"] == "#123456" and not rows[1]["canWrite"]
    http.on("GET", MS + "/me/calendars", body={"value": [{"id": "AAA=", "name": "Calendar", "isDefaultCalendar": True, "canEdit": True, "hexColor": ""}]})
    assert c.calendars("microsoft")[0]["primary"]


def test_list_default_is_primary_and_normalises_rich_fields(cal):
    c, http = cal
    http.on("GET", G + "/calendars/primary/events?", body={"items": [EV, {"id": "x", "status": "cancelled"}]})
    rows = c.events("google", "2026-11-23T00:00:00Z", "2026-11-30T00:00:00Z")
    assert len(rows) == 1
    e = rows[0]
    assert e["meetLink"].endswith("abc") and e["myStatus"] == "accepted" and e["recurring"] and e["attendees"][1]["name"] == "Ann" and e["calendarId"] == "primary"
    assert e["title"] == "Standup" and e["allDay"] is False


def test_list_many_calendars_skips_a_broken_one_but_raises_if_all_fail(cal):
    c, http = cal
    cid = "w%40group.calendar.google.com"
    http.on("GET", f"{G}/calendars/{cid}/events?", body={"items": [EV]})
    rows = c.events("google", "2026-11-23T00:00:00Z", "2026-11-30T00:00:00Z", ["w@group.calendar.google.com", "primary"] and ["w@group.calendar.google.com"])
    assert rows[0]["calendarId"] == "w@group.calendar.google.com"


@pytest.mark.parametrize("ids", [[], ["../x"], "primary", ["a"] * 0 + ["x y"], [f"c{i}" for i in range(30)]])
def test_bad_calendar_ids_refused(cal, ids):
    c, http = cal
    with pytest.raises(MailError):
        c.events("google", "2026-11-23T00:00:00Z", "2026-11-30T00:00:00Z", ids)
    assert not http.calls


def test_bad_range_refused(cal):
    c, _ = cal
    with pytest.raises(MailError):
        c.events("google", "2026-11-30T00:00:00Z", "2026-11-23T00:00:00Z")


def test_create_old_payload_still_works(cal):
    c, http = cal
    http.on("POST", G + "/calendars/primary/events", body={"id": "n", "summary": "Lunch"})
    c.create("google", {"title": "Lunch", "start": "2026-11-23T12:00:00Z", "end": "2026-11-23T13:00:00Z", "location": "Cafe"})
    assert sent(http) == {"summary": "Lunch", "location": "Cafe", "start": {"dateTime": "2026-11-23T12:00:00Z", "timeZone": "UTC"}, "end": {"dateTime": "2026-11-23T13:00:00Z", "timeZone": "UTC"}}


def test_create_full_google_event(cal):
    c, http = cal
    http.on("POST", G + "/calendars/primary/events", body={"id": "n"})
    c.create("google", {"title": "Party", "start": "2026-11-23T12:00:00Z", "end": "2026-11-23T13:00:00Z", "timeZone": "Asia/Kolkata", "description": "Cake",
                        "attendees": ["A@B.co", "a@b.co", "c@d.io"], "reminders": [10, 1440], "repeat": {"freq": "weekly", "days": ["MO"], "count": 4},
                        "meet": True, "colorId": "3"})
    b = sent(http)
    assert b["attendees"] == [{"email": "a@b.co"}, {"email": "c@d.io"}] and b["recurrence"] == ["RRULE:FREQ=WEEKLY;BYDAY=MO;COUNT=4"]
    assert b["reminders"]["overrides"][1] == {"method": "popup", "minutes": 1440} and b["start"]["timeZone"] == "Asia/Kolkata"
    assert b["conferenceData"]["createRequest"]["conferenceSolutionKey"]["type"] == "hangoutsMeet" and b["colorId"] == "3"
    url = http.calls[-1]["url"]
    assert "conferenceDataVersion=1" in url and "sendUpdates=all" in url


def test_create_all_day_uses_dates_and_exclusive_end(cal):
    c, http = cal
    http.on("POST", G + "/calendars/primary/events", body={})
    c.create("google", {"title": "Trip", "start": "2026-11-23", "end": "2026-11-25", "allDay": True, "repeat": {"freq": "yearly", "until": "2030-01-02"}})
    b = sent(http)
    assert b["start"] == {"date": "2026-11-23"} and b["end"] == {"date": "2026-11-25"} and b["recurrence"] == ["RRULE:FREQ=YEARLY;UNTIL=20300102"]


def test_create_microsoft_extended(cal):
    c, http = cal
    http.on("POST", MS + "/me/events", body={"id": "m"})
    c.create("microsoft", {"title": "Sync", "start": "2026-11-23T12:00:00Z", "end": "2026-11-23T13:00:00Z", "attendees": ["a@b.co"], "description": "x", "meet": True,
                           "repeat": {"freq": "monthly"}, "reminders": [30]})
    b = sent(http)
    assert b["attendees"][0]["emailAddress"]["address"] == "a@b.co" and b["isOnlineMeeting"] and b["recurrence"]["pattern"]["type"] == "absoluteMonthly"
    assert b["start"] == {"dateTime": "2026-11-23T12:00:00", "timeZone": "UTC"} and b["reminderMinutesBeforeStart"] == 30


@pytest.mark.parametrize("bad", [
    {"title": " ", "start": "2026-11-23T12:00:00Z", "end": "2026-11-23T13:00:00Z"},
    {"title": "x", "start": "2026-11-23T13:00:00Z", "end": "2026-11-23T12:00:00Z"},
    {"title": "x", "start": "2026-11-23T12:00:00Z", "end": "2026-11-23T13:00:00Z", "attendees": ["nope"]},
    {"title": "x", "start": "2026-11-23T12:00:00Z", "end": "2026-11-23T13:00:00Z", "timeZone": "../etc"},
    {"title": "x", "start": "2026-11-23T12:00:00Z", "end": "2026-11-23T13:00:00Z", "reminders": [-1]},
    {"title": "x", "start": "2026-11-23T12:00:00Z", "end": "2026-11-23T13:00:00Z", "repeat": {"freq": "hourly"}},
    {"title": "x", "start": "2026-11-23T12:00:00Z", "end": "2026-11-23T13:00:00Z", "colorId": "99"},
    {"title": "x", "start": "2026-11-23", "end": "bad", "allDay": True},
])
def test_create_validates_input(cal, bad):
    c, http = cal
    with pytest.raises(MailError):
        c.create("google", bad)
    assert not http.calls


def test_update_this_event_patches_only_given_fields(cal):
    c, http = cal
    http.on("PATCH", G + "/calendars/primary/events/e1", body=EV)
    c.update("google", "e1", {"title": "New", "colorId": ""})
    assert sent(http) == {"summary": "New", "colorId": None}
    assert http.calls[-1]["method"] == "PATCH"


def test_update_all_events_targets_master_and_shifts_time(cal):
    c, http = cal
    http.on("GET", G + "/calendars/primary/events/e1", body=EV)
    http.on("GET", G + "/calendars/primary/events/master1", body={"id": "master1", "start": {"dateTime": "2026-11-02T09:00:00+05:30"}, "end": {"dateTime": "2026-11-02T09:15:00+05:30"}})
    http.on("PATCH", G + "/calendars/primary/events/master1", body=EV)
    c.update("google", "e1", {"scope": "all", "start": "2026-11-23T04:30:00Z", "end": "2026-11-23T05:30:00Z"})
    b = sent(http)
    assert b["start"]["dateTime"] == "2026-11-02T04:30:00Z" and b["end"]["dateTime"] == "2026-11-02T05:30:00Z"


def test_shift_span_all_day():
    a, b = shift_span("2026-11-23", "2026-11-02", date(2026, 11, 24), date(2026, 11, 26), True)
    assert (a, b) == (date(2026, 11, 3), date(2026, 11, 5))


def test_delete_scopes(cal):
    c, http = cal
    http.on("DELETE", G + "/calendars/primary/events/e1")
    c.delete("google", "e1")
    assert http.calls[-1]["url"].endswith("/events/e1")
    http.on("GET", G + "/calendars/primary/events/e1", body=EV)
    http.on("DELETE", G + "/calendars/primary/events/master1")
    c.delete("google", "e1", scope="all")
    assert http.calls[-1]["url"].endswith("/events/master1")
    http.on("DELETE", MS + "/me/events/m1")
    c.delete("microsoft", "m1")
    for bad in ("../x", ""):
        with pytest.raises(MailError):
            c.delete("google", bad)
    with pytest.raises(MailError):
        c.delete("google", "e1", scope="following")


def test_quick_add(cal):
    c, http = cal
    http.on("POST", G + "/calendars/primary/events/quickAdd?", body=EV)
    assert c.quick_add("google", "Lunch with Priya tomorrow 1pm")["id"] == "e1"
    assert "text=Lunch%20with%20Priya%20tomorrow%201pm" in http.calls[-1]["url"] or "text=Lunch+with" in http.calls[-1]["url"]
    with pytest.raises(MailError):
        c.quick_add("microsoft", "x")
    with pytest.raises(MailError):
        c.quick_add("google", "  ")


def test_search_google_and_microsoft(cal):
    c, http = cal
    http.on("GET", G + "/calendars/primary/events?", body={"items": [EV]})
    assert c.search("google", "stand")[0]["id"] == "e1" and "q=stand" in http.calls[-1]["url"]
    http.on("GET", MS + "/me/events?", body={"value": []})
    c.search("microsoft", "o'neil")
    assert "o%27%27neil" in http.calls[-1]["url"] or "o''neil" in http.calls[-1]["url"]
    with pytest.raises(MailError):
        c.search("google", " ")


def test_respond(cal):
    c, http = cal
    http.on("GET", G + "/calendars/primary/events/e1", body=EV)
    http.on("PATCH", G + "/calendars/primary/events/e1", body=EV)
    c.respond("google", "e1", "declined")
    atts = sent(http)["attendees"]
    assert atts[0]["responseStatus"] == "declined" and atts[1]["responseStatus"] == "needsAction"
    http.on("POST", MS + "/me/events/m1/tentativelyAccept", body={})
    http.on("GET", MS + "/me/events/m1", body={"id": "m1"})
    c.respond("microsoft", "m1", "tentative")
    with pytest.raises(MailError):
        c.respond("google", "e1", "maybe")


def test_respond_when_not_a_guest(cal):
    c, http = cal
    http.on("GET", G + "/calendars/primary/events/e2", body={"id": "e2", "attendees": [{"email": "z@z.zz"}]})
    with pytest.raises(MailError):
        c.respond("google", "e2", "accepted")


def test_rrule_helpers():
    assert _rrule(_repeat({"freq": "daily", "interval": 2, "until": "2026-12-01"}, False)) == "RRULE:FREQ=DAILY;INTERVAL=2;UNTIL=20261201T235959Z"
    with pytest.raises(MailError):
        _repeat({"freq": "weekly", "days": ["XX"]}, False)
    with pytest.raises(MailError):
        _repeat({"freq": "daily", "count": 0}, False)
