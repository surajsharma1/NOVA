from datetime import datetime, timedelta, timezone

from assistant.office import Office
from core.mail_oauth import MailError

NOW = datetime(2026, 11, 23, 8, 0, tzinfo=timezone.utc)


class FakeMail:
    def __init__(self, connected=("google",), inbox=None, fail=()):
        self.connected, self.inbox, self.fail = connected, inbox or {}, fail

    def status(self):
        return [{"id": n, "name": n, "connected": n in self.connected} for n in ("google", "microsoft")]

    def list(self, name, query="", page=""):
        if name in self.fail:
            raise MailError(f"{name} is down")
        return {"messages": self.inbox.get(name, []), "next": ""}


class FakeWs:
    def __init__(self, events=None, tasks=None, fail=()):
        self.events_by, self.tasks_by, self.fail, self.calls = events or {}, tasks or {}, fail, []

    def events(self, name, start, end):
        self.calls.append((name, start, end))
        if name in self.fail:
            raise MailError(f"{name} is down")
        return self.events_by.get(name, [])

    def tasks(self, name):
        return self.tasks_by.get(name, [])

    def add_task(self, name, title):
        self.calls.append(("add", name, title))


def ev(title, hour, minute=0, day=23, all_day=False):
    t = datetime(2026, 11, day, hour, minute, tzinfo=timezone.utc)
    return {"id": title, "title": title, "start": t.strftime("%Y-%m-%dT%H:%M:%SZ"), "end": (t + timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%SZ"), "allDay": all_day, "location": ""}


def office(mail=None, ws=None):
    return Office(mail or FakeMail(), ws or FakeWs(), now=lambda: NOW, tz=timezone.utc)


def test_agenda_lists_todays_events_in_time_order():
    r = office(ws=FakeWs({"google": [ev("Lunch", 12, 30), ev("Standup", 9)]})).agenda("today")
    assert r == "You have 2 events today: Standup at 9:00 AM, and Lunch at 12:30 PM."


def test_agenda_one_event_empty_and_all_day():
    assert office(ws=FakeWs({"google": [ev("Review", 15)]})).agenda("today") == "You have one event today: Review at 3:00 PM."
    assert office().agenda("today") == "Your calendar is clear today."
    assert "Holiday all day" in office(ws=FakeWs({"google": [ev("Holiday", 0, all_day=True)]})).agenda("today")


def test_agenda_asks_only_for_the_right_day_range():
    ws = FakeWs()
    office(ws=ws).agenda("tomorrow")
    assert ws.calls == [("google", "2026-11-24T00:00:00Z", "2026-11-25T00:00:00Z")]


def test_next_event_looks_a_week_ahead_and_skips_the_past():
    r = office(ws=FakeWs({"google": [ev("Earlier", 7), ev("Planning", 14, day=25)]})).agenda("next")
    assert r == "Your next event is Planning at 2:00 PM on Wednesday."
    assert office().agenda("next") == "You have nothing scheduled in the next week."


def test_events_from_two_accounts_are_merged():
    mail = FakeMail(connected=("google", "microsoft"))
    r = office(mail, FakeWs({"google": [ev("A", 11)], "microsoft": [ev("B", 10)]})).agenda("today")
    assert r.startswith("You have 2 events today: B at 10:00 AM, and A at 11:00 AM")


def test_one_failing_account_does_not_hide_the_other():
    mail = FakeMail(connected=("google", "microsoft"))
    r = office(mail, FakeWs({"microsoft": [ev("B", 10)]}, fail=("google",))).agenda("today")
    assert "B at 10:00 AM" in r and "google is down" in r


def test_nothing_connected_says_where_to_sign_in():
    assert "Mail page" in office(FakeMail(connected=())).agenda("today")
    assert "Mail page" in office(FakeMail(connected=())).unread()


def test_unread_counts_and_names_the_latest_sender():
    msgs = [{"id": "1", "from": "Ann Lee <ann@x.com>", "subject": "Lunch tomorrow", "unread": True}, {"id": "2", "from": "Bob", "subject": "Old", "unread": False},
            {"id": "3", "from": "Cy", "subject": "Hi", "unread": True}]
    assert office(FakeMail(inbox={"google": msgs})).unread() == "You have 2 unread emails. The latest is from Ann Lee: Lunch tomorrow."
    assert office(FakeMail(inbox={"google": msgs[1:2]})).unread() == "You have no unread emails."
    assert office(FakeMail(inbox={"google": msgs[:1]})).unread().startswith("You have one unread email.")


def test_tasks_summary_and_add():
    ws = FakeWs(tasks={"google": [{"id": "1", "title": "Buy milk", "done": False, "due": ""}, {"id": "2", "title": "Call Ann", "done": False, "due": ""},
                                  {"id": "3", "title": "Pay rent", "done": False, "due": ""}, {"id": "4", "title": "Fix bike", "done": False, "due": ""}]})
    o = office(ws=ws)
    assert o.tasks() == "You have 4 tasks. First: Buy milk, Call Ann, and Pay rent."
    assert office().tasks() == "Your task list is empty."
    assert o.add_task("water the plants") == "Added water the plants to your tasks."
    assert ws.calls[-1] == ("add", "google", "water the plants")


def test_add_task_prefers_google():
    ws = FakeWs()
    office(FakeMail(connected=("microsoft", "google")), ws).add_task("x")
    assert ws.calls[-1][1] == "google"


def test_day_boundaries_follow_daylight_saving_time():
    from zoneinfo import ZoneInfo
    ny = ZoneInfo("America/New_York")
    ws = FakeWs()
    # 1 November 2026: clocks go back, so the local day is 25 hours long (midnight EDT = 04:00Z, next midnight EST = 05:00Z)
    Office(FakeMail(), ws, now=lambda: datetime(2026, 11, 1, 16, 0, tzinfo=timezone.utc), tz=ny).agenda("today")
    assert ws.calls == [("google", "2026-11-01T04:00:00Z", "2026-11-02T05:00:00Z")]
    ws2 = FakeWs()
    Office(FakeMail(), ws2, now=lambda: datetime(2026, 10, 31, 16, 0, tzinfo=timezone.utc), tz=ny).agenda("tomorrow")
    assert ws2.calls == [("google", "2026-11-01T04:00:00Z", "2026-11-02T05:00:00Z")]
