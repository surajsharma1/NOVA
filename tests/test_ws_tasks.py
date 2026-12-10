import json

import pytest

from core.mail import MailService
from core.mail_oauth import MailError
from core.ws_tasks import TasksService, register_tasks
from tests.test_workspace import FakeHttp, Mem

G = "https://tasks.googleapis.com/tasks/v1"
MS = "https://graph.microsoft.com/v1.0"


@pytest.fixture
def svc():
    secrets, http = Mem(), FakeHttp()
    mail = MailService(Mem(), secrets, http=http, now=lambda: 1000.0)
    for n in ("google", "microsoft"):
        secrets.set(f"mail_{n}_token", json.dumps({"access": "tok", "refresh": "r", "expires_at": 9999.0, "email": "me@example.com", "v": 2}))
    return TasksService(mail), http


def last(http):
    c = http.calls[-1]
    return {**c, "body": json.loads(c["body"]) if isinstance(c["body"], str) else c["body"]}


def _unused(http):
    return http.calls[-1]


def test_lists_and_default(svc):
    s, http = svc
    http.on("GET", G + "/users/@me/lists", body={"items": [{"id": "L1", "title": "My Tasks"}, {"id": "L2", "title": "Work"}]})
    assert s.lists("google") == [{"id": "L1", "title": "My Tasks", "default": True}, {"id": "L2", "title": "Work", "default": False}]


def test_list_create_rename_delete(svc):
    s, http = svc
    http.on("POST", G + "/users/@me/lists", body={"id": "L3", "title": "Home"})
    assert s.create_list("google", " Home ")["id"] == "L3"
    http.on("PATCH", G + "/users/@me/lists/L3", body={})
    s.rename_list("google", "L3", "House")
    assert last(http)["body"] == {"title": "House"}
    http.on("DELETE", G + "/users/@me/lists/L3")
    s.delete_list("google", "L3")
    with pytest.raises(MailError):
        s.create_list("google", "  ")
    with pytest.raises(MailError):
        s.delete_list("google", "../x")


def test_tasks_parse_star_subtask_and_default_list(svc):
    s, http = svc
    http.on("GET", G + "/lists/@default/tasks?", body={"items": [
        {"id": "t1", "title": "★ Pay rent", "status": "needsAction", "due": "2026-12-01T00:00:00.000Z", "notes": "n", "position": "01"},
        {"id": "t2", "title": "Sub", "status": "completed", "parent": "t1", "completed": "2026-12-02T10:00:00.000Z"}]})
    rows = s.tasks("google", "", True)
    assert rows[0] | {"x": 1} == {"id": "t1", "title": "Pay rent", "done": False, "due": "2026-12-01", "notes": "n", "parent": "", "position": "01", "starred": True, "completed": "", "listId": "@default", "x": 1}
    assert rows[1]["parent"] == "t1" and rows[1]["done"] and rows[1]["completed"] == "2026-12-02"
    assert "showCompleted=true" in last(http)["url"]


def test_tasks_pages(svc):
    s, http = svc
    http.routes.clear()
    pages = iter([{"items": [{"id": "a", "title": "A"}], "nextPageToken": "P2"}, {"items": [{"id": "b", "title": "B"}]}])
    def paged(method, url, headers=None, form=None, body=None):
        http.calls.append({"method": method, "url": url, "headers": headers or {}, "body": body})
        return 200, next(pages)
    s._m._http = paged
    assert [t["id"] for t in s.tasks("google", "L1")] == ["a", "b"]
    assert "pageToken=P2" in http.calls[-1]["url"]


def test_add_full_and_validation(svc):
    s, http = svc
    http.on("POST", G + "/lists/L1/tasks", body={"id": "n1", "title": "★ Call", "notes": "x", "due": "2026-12-05T00:00:00.000Z"})
    t = s.add("google", "Call", "L1", "x", "2026-12-05", "p1", "q1", True)
    assert t["starred"] and t["due"] == "2026-12-05"
    c = last(http)
    assert "parent=p1" in c["url"] and "previous=q1" in c["url"]
    assert c["body"] == {"title": "★ Call", "notes": "x", "due": "2026-12-05T00:00:00.000Z"}
    for bad in ({"title": "  "}, {"title": "a", "due": "tomorrow"}, {"title": "a", "notes": "x" * 9000}, {"title": "a", "list_id": "a/b"}):
        with pytest.raises(MailError):
            s.add("google", **bad)


def test_update_clears_due_and_stars(svc):
    s, http = svc
    http.on("PATCH", G + "/lists/L1/tasks/t1", body={})
    s.update("google", "t1", "L1", {"due": "", "notes": "hi"})
    assert last(http)["body"] == {"due": None, "notes": "hi"}
    s.update("google", "t1", "L1", {"title": "T", "starred": True})
    assert last(http)["body"] == {"title": "★ T"}
    with pytest.raises(MailError):
        s.update("google", "t1", "L1", {})


def test_done_undone_delete_move_clear(svc):
    s, http = svc
    http.on("PATCH", G + "/lists/@default/tasks/t1", body={})
    s.set_done("google", "t1", "", True)
    assert last(http)["body"] == {"status": "completed"}
    s.set_done("google", "t1", "", False)
    assert last(http)["body"] == {"status": "needsAction", "completed": None}
    http.on("DELETE", G + "/lists/@default/tasks/t1")
    s.delete("google", "t1")
    http.on("POST", G + "/lists/L1/tasks/t1/move", body={})
    s.move("google", "t1", "L1", "p", "q")
    assert last(http)["url"].endswith("/move?parent=p&previous=q")
    s.move("google", "t1", "L1")
    assert last(http)["url"].endswith("/t1/move")
    http.on("POST", G + "/lists/L1/clear")
    s.clear_completed("google", "L1")
    assert last(http)["url"].endswith("/lists/L1/clear")


def test_microsoft_paths(svc):
    s, http = svc
    http.on("GET", MS + "/me/todo/lists?", body={"value": [{"id": "D1"}]})
    http.on("GET", MS + "/me/todo/lists/D1/tasks?", body={"value": [{"id": "x1", "title": "Pay", "status": "notStarted", "importance": "high", "body": {"content": "n"},
                                                                  "dueDateTime": {"dateTime": "2026-11-28T09:30:00.0000000"}}]})
    t = s.tasks("microsoft")[0]
    assert t["starred"] and t["notes"] == "n" and t["due"] == "2026-11-28T09:30" and t["listId"] == "D1"
    with pytest.raises(MailError):
        s.move("microsoft", "x1")


def test_api_registration_keeps_old_payloads(svc):
    s, http = svc
    reg = {}
    register_tasks(lambda name, fn: reg.__setitem__(name, fn), s)
    http.on("GET", G + "/lists/@default/tasks?", body={"items": [{"id": "t1", "title": "A"}]})
    assert reg["tasks.list"]({"provider": "google"})[0]["id"] == "t1"
    http.on("DELETE", G + "/lists/@default/tasks/t1")
    assert reg["tasks.delete"]({"provider": "google", "id": "t1"}) == {}
    with pytest.raises(MailError):
        reg["tasks.list"]({"provider": "google", "showCompleted": "yes"})
