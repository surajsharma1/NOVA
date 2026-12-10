"""Google Tasks (and Microsoft To Do) in full: several lists, notes, due dates, subtasks, reordering, starring and clearing completed.
Starred: Google Tasks has no star, so a starred task carries a leading STAR marker in its title; the engine strips it into `starred`
(Microsoft uses its native `importance`). Pure logic: the network goes through MailService.request."""
import re

from core.mail_oauth import MailError, provider
from core.workspace import GRAPH, MAX_ITEMS, MAX_TITLE, check_id, qs

GBASE = "https://tasks.googleapis.com/tasks/v1"
STAR = "★ "
MAX_NOTES, MAX_PAGES = 8000, 5
_DUE = re.compile(r"\d{4}-\d{2}-\d{2}(T\d{2}:\d{2})?\Z")


def _list_id(value) -> str:
    return "@default" if value in (None, "", "@default") else check_id(value)


def _title(value, what="title") -> str:
    t = " ".join(str(value or "").split())
    if not t or len(t) > MAX_TITLE or not t.isprintable():
        raise MailError(f"Give it a {what} (up to {MAX_TITLE} characters)")
    return t


def _notes(value) -> str:
    n = str(value or "").replace("\r\n", "\n").strip()
    if len(n) > MAX_NOTES:
        raise MailError(f"Details can be up to {MAX_NOTES} characters")
    return n


def _due(value) -> str:
    d = str(value or "").strip()
    if d and not _DUE.match(d):
        raise MailError("That due date isn't valid")
    return d


class TasksService:
    def __init__(self, mail):
        self._m = mail

    def _call(self, name, method, url, body=None):
        provider(name)
        return self._m.request(name, method, url, body)

    # ---- lists
    def lists(self, name: str) -> list:
        provider(name)
        if name == "google":
            data = self._call(name, "GET", f"{GBASE}/users/@me/lists?" + qs({"maxResults": MAX_ITEMS}))
            rows = [{"id": x.get("id", ""), "title": x.get("title") or "(untitled)", "default": False} for x in data.get("items", [])]
            return [{**r, "default": i == 0} for i, r in enumerate(rows)]
        data = self._call(name, "GET", f"{GRAPH}/me/todo/lists?" + qs({"$top": MAX_ITEMS}))
        return [{"id": x.get("id", ""), "title": x.get("displayName") or "(untitled)", "default": x.get("wellknownListName") == "defaultList"} for x in data.get("value", [])]

    def create_list(self, name: str, title: str) -> dict:
        t = _title(title, "name")
        if name == "google":
            x = self._call(name, "POST", f"{GBASE}/users/@me/lists", {"title": t})
            return {"id": x.get("id", ""), "title": x.get("title", t), "default": False}
        x = self._call(name, "POST", f"{GRAPH}/me/todo/lists", {"displayName": t})
        return {"id": x.get("id", ""), "title": x.get("displayName", t), "default": False}

    def _list_url(self, name: str, list_id) -> str:
        if name == "google":
            return f"{GBASE}/lists/{_list_id(list_id)}"
        lid = check_id(list_id) if list_id else self._ms_default()
        return f"{GRAPH}/me/todo/lists/{lid}"

    def _ms_default(self) -> str:
        data = self._call("microsoft", "GET", f"{GRAPH}/me/todo/lists?" + qs({"$filter": "wellknownListName eq 'defaultList'"}))
        items = data.get("value") or []
        if not items:
            raise MailError("I couldn't find your default Microsoft To Do list")
        return check_id(items[0]["id"])

    def rename_list(self, name: str, list_id: str, title: str) -> None:
        t = _title(title, "name")
        url = f"{GBASE}/users/@me/lists/{check_id(list_id)}" if name == "google" else self._list_url(name, check_id(list_id))
        self._call(name, "PATCH", url, {"title": t} if name == "google" else {"displayName": t})

    def delete_list(self, name: str, list_id: str) -> None:
        url = f"{GBASE}/users/@me/lists/{check_id(list_id)}" if name == "google" else self._list_url(name, check_id(list_id))
        self._call(name, "DELETE", url)

    # ---- tasks
    @staticmethod
    def _g_task(t: dict, list_id: str) -> dict:
        raw = t.get("title") or ""
        starred = raw.startswith(STAR)
        return {"id": t.get("id", ""), "title": (raw[len(STAR):] if starred else raw) or "(untitled)", "done": t.get("status") == "completed", "due": (t.get("due") or "")[:10],
                "notes": t.get("notes", ""), "parent": t.get("parent", ""), "position": t.get("position", ""), "starred": starred,
                "completed": (t.get("completed") or "")[:10], "listId": list_id}

    @staticmethod
    def _ms_task(t: dict, list_id: str) -> dict:
        due = (t.get("dueDateTime") or {}).get("dateTime") or ""
        hhmm = due[11:16] if len(due) >= 16 and due[11:16] != "00:00" else ""
        return {"id": t.get("id", ""), "title": t.get("title") or "(untitled)", "done": t.get("status") == "completed", "due": due[:10] + (f"T{hhmm}" if hhmm else ""),
                "notes": (t.get("body") or {}).get("content", ""), "parent": "", "position": "", "starred": t.get("importance") == "high",
                "completed": ((t.get("completedDateTime") or {}).get("dateTime") or "")[:10], "listId": list_id}

    def tasks(self, name: str, list_id: str = "", show_completed: bool = False) -> list:
        provider(name)
        if name == "google":
            lid, out, token = _list_id(list_id), [], ""
            for _ in range(MAX_PAGES):
                params = {"showCompleted": "true" if show_completed else "false", "showHidden": "true" if show_completed else "false", "maxResults": MAX_ITEMS}
                if token:
                    params["pageToken"] = token
                data = self._call(name, "GET", f"{GBASE}/lists/{lid}/tasks?" + qs(params))
                out += [self._g_task(t, lid) for t in data.get("items", [])]
                token = data.get("nextPageToken", "")
                if not token:
                    break
            return out
        base = self._list_url(name, list_id)
        lid = base.rsplit("/", 1)[1]
        params = {"$top": MAX_ITEMS}
        if not show_completed:
            params["$filter"] = "status ne 'completed'"
        data = self._call(name, "GET", f"{base}/tasks?" + qs(params))
        return [self._ms_task(t, lid) for t in data.get("value", [])]

    def add(self, name: str, title: str, list_id: str = "", notes: str = "", due: str = "", parent: str = "", previous: str = "", starred: bool = False) -> dict:
        t, n, d = _title(title), _notes(notes), _due(due)
        provider(name)
        if name == "google":
            lid = _list_id(list_id)
            body = {"title": (STAR if starred else "") + t}
            if n:
                body["notes"] = n
            if d:
                body["due"] = f"{d[:10]}T00:00:00.000Z"
            params = {k: check_id(v) for k, v in (("parent", parent), ("previous", previous)) if v}
            url = f"{GBASE}/lists/{lid}/tasks" + (f"?{qs(params)}" if params else "")
            return self._g_task(self._call(name, "POST", url, body), lid)
        base = self._list_url(name, list_id)
        body = {"title": t}
        if n:
            body["body"] = {"content": n, "contentType": "text"}
        if d:
            body["dueDateTime"] = {"dateTime": (d if "T" in d else d + "T00:00") + ":00", "timeZone": "UTC"}
        if starred:
            body["importance"] = "high"
        return self._ms_task(self._call(name, "POST", f"{base}/tasks", body), base.rsplit("/", 1)[1])

    def _task_url(self, name: str, task_id: str, list_id: str) -> str:
        return f"{self._list_url(name, list_id)}/tasks/{check_id(task_id)}"

    def update(self, name: str, task_id: str, list_id: str = "", fields: dict | None = None) -> None:
        f = fields or {}
        url, body = self._task_url(name, task_id, list_id), {}
        google = name == "google"
        if "title" in f or "starred" in f:
            if "title" not in f:
                raise MailError("Send the title along with the star")
            t = _title(f["title"])
            if google:
                body["title"] = (STAR if f.get("starred") else "") + t
            else:
                body["title"] = t
        if "starred" in f and not google:
            body["importance"] = "high" if f["starred"] else "normal"
        if "notes" in f:
            n = _notes(f["notes"])
            body["notes" if google else "body"] = n if google else {"content": n, "contentType": "text"}
        if "due" in f:
            d = _due(f["due"])
            if google:
                body["due"] = f"{d[:10]}T00:00:00.000Z" if d else None
            else:
                body["dueDateTime"] = {"dateTime": (d if "T" in d else d + "T00:00") + ":00", "timeZone": "UTC"} if d else None
        if not body:
            raise MailError("Nothing to change")
        self._call(name, "PATCH", url, body)

    def set_done(self, name: str, task_id: str, list_id: str = "", done: bool = True) -> None:
        if name == "google":
            body = {"status": "completed"} if done else {"status": "needsAction", "completed": None}
        else:
            body = {"status": "completed" if done else "notStarted"}
        self._call(name, "PATCH", self._task_url(name, task_id, list_id), body)

    def delete(self, name: str, task_id: str, list_id: str = "") -> None:
        self._call(name, "DELETE", self._task_url(name, task_id, list_id))

    def move(self, name: str, task_id: str, list_id: str = "", parent: str = "", previous: str = "") -> None:
        """Re-order / indent / outdent (Google only: parent = new parent task or "" for top level; previous = sibling to follow or "" for first)."""
        if name != "google":
            raise MailError("Microsoft To Do can't reorder or nest tasks")
        params = {k: check_id(v) for k, v in (("parent", parent), ("previous", previous)) if v}
        url = f"{self._task_url(name, task_id, list_id)}/move" + (f"?{qs(params)}" if params else "")
        self._call(name, "POST", url)

    def clear_completed(self, name: str, list_id: str = "") -> None:
        if name == "google":
            self._call(name, "POST", f"{GBASE}/lists/{_list_id(list_id)}/clear")
            return
        for t in self.tasks(name, list_id, show_completed=True):
            if t["done"]:
                self.delete(name, t["id"], t["listId"])


def register_tasks(reg, svc: TasksService) -> None:
    """The tasks.* api methods. A missing listId means the account's default list; old payloads keep working."""
    def s(p, k, d=""):
        v = p.get(k, d)
        if not isinstance(v, str):
            raise MailError(f"'{k}' must be a string")
        return v

    def flag(p, k):
        v = p.get(k, False)
        if not isinstance(v, bool):
            raise MailError(f"'{k}' must be true or false")
        return v

    def update(p):
        fields = {k: (flag(p, k) if k == "starred" else s(p, k)) for k in ("title", "notes", "due", "starred") if k in p}
        svc.update(s(p, "provider"), s(p, "id"), s(p, "listId"), fields)
        return {}

    def call(fn, *a):
        fn(*a)
        return {}

    pr, lid = (lambda p: s(p, "provider")), (lambda p: s(p, "listId"))
    reg("tasks.lists", lambda p: svc.lists(pr(p)))
    reg("tasks.listCreate", lambda p: svc.create_list(pr(p), s(p, "title")))
    reg("tasks.listRename", lambda p: call(svc.rename_list, pr(p), s(p, "listId"), s(p, "title")))
    reg("tasks.listDelete", lambda p: call(svc.delete_list, pr(p), s(p, "listId")))
    reg("tasks.list", lambda p: svc.tasks(pr(p), lid(p), flag(p, "showCompleted")))
    reg("tasks.add", lambda p: svc.add(pr(p), s(p, "title"), lid(p), s(p, "notes"), s(p, "due"), s(p, "parent"), s(p, "previous"), flag(p, "starred")))
    reg("tasks.update", update)
    reg("tasks.move", lambda p: call(svc.move, pr(p), s(p, "id"), lid(p), s(p, "parent"), s(p, "previous")))
    reg("tasks.done", lambda p: call(svc.set_done, pr(p), s(p, "id"), lid(p), True))
    reg("tasks.undone", lambda p: call(svc.set_done, pr(p), s(p, "id"), lid(p), False))
    reg("tasks.delete", lambda p: call(svc.delete, pr(p), s(p, "id"), lid(p)))
    reg("tasks.clearCompleted", lambda p: call(svc.clear_completed, pr(p), lid(p)))
