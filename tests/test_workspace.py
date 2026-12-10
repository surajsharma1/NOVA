import json

import pytest

from core.mail import MailService
from core.mail_oauth import MailError
from core.workspace import Workspace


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
def ws():
    secrets, http = Mem(), FakeHttp()
    mail = MailService(Mem(), secrets, http=http, now=lambda: 1000.0)
    for n in ("google", "microsoft"):
        secrets.set(f"mail_{n}_token", json.dumps({"access": "tok", "refresh": "r", "expires_at": 9999.0, "email": "me@example.com", "v": 2}))
    return Workspace(mail), http


G_CAL, G_TASKS, MS = "https://www.googleapis.com/calendar/v3/calendars/primary/events", "https://tasks.googleapis.com/tasks/v1/lists/@default/tasks", "https://graph.microsoft.com/v1.0"


# ---------- calendar ----------
def test_google_calendar_list_and_normalise(ws):
    w, http = ws
    http.on("GET", G_CAL + "?", body={"items": [
        {"id": "e1", "summary": "Standup", "start": {"dateTime": "2026-11-23T09:00:00+05:30"}, "end": {"dateTime": "2026-11-23T09:15:00+05:30"}, "location": "Room 1"},
        {"id": "e2", "start": {"date": "2026-11-24"}, "end": {"date": "2026-11-25"}}]})
    events = w.events("google", "2026-11-23T00:00:00Z", "2026-11-30T00:00:00Z")
    assert events[0] == {"id": "e1", "title": "Standup", "start": "2026-11-23T09:00:00+05:30", "end": "2026-11-23T09:15:00+05:30", "allDay": False, "location": "Room 1"}
    assert events[1]["allDay"] and events[1]["title"] == "(no title)" and events[1]["start"] == "2026-11-24"
    assert "timeMin=2026-11-23T00%3A00%3A00Z" in http.calls[0]["url"] and "singleEvents=true" in http.calls[0]["url"]


def test_microsoft_calendar_list_asks_for_utc_and_normalises(ws):
    w, http = ws
    http.on("GET", MS + "/me/calendarView?", body={"value": [
        {"id": "m1", "subject": "Review", "isAllDay": False, "start": {"dateTime": "2026-11-23T10:00:00.0000000"}, "end": {"dateTime": "2026-11-23T11:00:00.0000000"},
         "location": {"displayName": "Teams"}},
        {"id": "m2", "subject": "Holiday", "isAllDay": True, "start": {"dateTime": "2026-11-26T00:00:00.0000000"}, "end": {"dateTime": "2026-11-27T00:00:00.0000000"}, "location": {}}]})
    events = w.events("microsoft", "2026-11-23T00:00:00Z", "2026-11-30T00:00:00Z")
    assert events[0]["start"] == "2026-11-23T10:00:00Z" and events[0]["location"] == "Teams" and not events[0]["allDay"]
    assert events[1]["allDay"] and events[1]["start"] == "2026-11-26"
    assert http.calls[0]["headers"]["Prefer"] == 'outlook.timezone="UTC"'


@pytest.mark.parametrize("start,end", [("nonsense", "2026-11-30T00:00:00Z"), ("2026-11-30T00:00:00Z", "2026-11-23T00:00:00Z"), ("", ""), ("2026-01-01T00:00:00Z", "2030-01-01T00:00:00Z")])
def test_bad_time_ranges_are_refused(ws, start, end):
    w, http = ws
    with pytest.raises(MailError):
        w.events("google", start, end)
    assert not http.calls


def test_create_and_delete_events(ws):
    w, http = ws
    http.on("POST", G_CAL, body={"id": "new1"})
    w.create_event("google", "Lunch", "2026-11-23T12:00:00Z", "2026-11-23T13:00:00Z", "Cafe")
    sent = json.loads(http.calls[-1]["body"])
    assert sent == {"summary": "Lunch", "location": "Cafe", "start": {"dateTime": "2026-11-23T12:00:00Z"}, "end": {"dateTime": "2026-11-23T13:00:00Z"}}
    http.on("POST", MS + "/me/events", body={"id": "n"})
    w.create_event("microsoft", "Lunch", "2026-11-23T12:00:00Z", "2026-11-23T13:00:00Z")
    sent = json.loads(http.calls[-1]["body"])
    assert sent["subject"] == "Lunch" and sent["start"] == {"dateTime": "2026-11-23T12:00:00", "timeZone": "UTC"}
    http.on("DELETE", G_CAL + "/e1")
    w.delete_event("google", "e1")
    http.on("DELETE", MS + "/me/events/m1")
    w.delete_event("microsoft", "m1")


def test_create_event_needs_a_title_and_a_valid_id_for_delete(ws):
    w, http = ws
    with pytest.raises(MailError):
        w.create_event("google", "  ", "2026-11-23T12:00:00Z", "2026-11-23T13:00:00Z")
    with pytest.raises(MailError):
        w.delete_event("google", "../x")
    assert not http.calls


# ---------- tasks ----------
def test_google_tasks_round_trip(ws):
    w, http = ws
    http.on("GET", G_TASKS + "?", body={"items": [{"id": "t1", "title": "Buy milk", "status": "needsAction", "due": "2026-11-25T00:00:00.000Z"}]})
    assert w.tasks("google") == [{"id": "t1", "title": "Buy milk", "done": False, "due": "2026-11-25"}]
    http.on("POST", G_TASKS, body={"id": "t2"})
    w.add_task("google", "Call Ann")
    assert json.loads(http.calls[-1]["body"]) == {"title": "Call Ann"}
    http.on("PATCH", G_TASKS + "/t1", body={})
    w.complete_task("google", "t1")
    assert json.loads(http.calls[-1]["body"]) == {"status": "completed"}
    http.on("DELETE", G_TASKS + "/t1")
    w.delete_task("google", "t1")


def test_microsoft_todo_finds_the_default_list_first(ws):
    w, http = ws
    http.on("GET", MS + "/me/todo/lists?", body={"value": [{"id": "L1"}]})
    http.on("GET", MS + "/me/todo/lists/L1/tasks?", body={"value": [{"id": "x1", "title": "Pay rent", "status": "notStarted", "dueDateTime": {"dateTime": "2026-11-28T00:00:00.0000000"}}]})
    assert w.tasks("microsoft") == [{"id": "x1", "title": "Pay rent", "done": False, "due": "2026-11-28"}]
    http.on("POST", MS + "/me/todo/lists/L1/tasks", body={"id": "x2"})
    w.add_task("microsoft", "Book flights")
    assert json.loads(http.calls[-1]["body"]) == {"title": "Book flights"}
    http.on("PATCH", MS + "/me/todo/lists/L1/tasks/x1", body={})
    w.complete_task("microsoft", "x1")
    assert json.loads(http.calls[-1]["body"]) == {"status": "completed"}


def test_task_titles_are_checked(ws):
    w, http = ws
    with pytest.raises(MailError):
        w.add_task("google", "   ")
    with pytest.raises(MailError):
        w.add_task("google", "x" * 600)
    assert not http.calls


# ---------- contacts ----------
def test_google_contacts_are_filtered_by_the_query(ws):
    w, http = ws
    http.on("GET", "https://people.googleapis.com/v1/people/me/connections?", body={"connections": [
        {"resourceName": "people/c1", "names": [{"displayName": "Ann Lee"}], "emailAddresses": [{"value": "ann@x.com"}], "phoneNumbers": [{"value": "+91 99999"}]},
        {"resourceName": "people/c2", "names": [{"displayName": "Bob"}], "emailAddresses": [{"value": "bob@y.com"}]}]})
    assert [c["name"] for c in w.contacts("google")] == ["Ann Lee", "Bob"]
    assert w.contacts("google", "ann") == [{"id": "people/c1", "name": "Ann Lee", "email": "ann@x.com", "phone": "+91 99999"}]
    assert [c["name"] for c in w.contacts("google", "y.com")] == ["Bob"]


def test_microsoft_contacts(ws):
    w, http = ws
    http.on("GET", MS + "/me/contacts?", body={"value": [{"id": "c9", "displayName": "Zed", "emailAddresses": [{"address": "zed@z.com"}], "mobilePhone": "123"}]})
    assert w.contacts("microsoft") == [{"id": "c9", "name": "Zed", "email": "zed@z.com", "phone": "123"}]
