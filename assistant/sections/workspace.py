"""Workspace: calendar events, tasks and contacts of the signed-in Google / Microsoft accounts (the pages' own handlers: cal.*, tasks.*, contacts.list)."""
from datetime import timedelta, timezone

from assistant.sections.base import SectionBase, SectionError, Target
from assistant.sections.match import count, pick, snippet, which_one
from assistant.sections.when import parse_when
from assistant.toolkit import ToolResult, _t

NO_ACCOUNT = "Sign in to Google or Microsoft on the Mail page first."
EVENT_DAYS, DEFAULT_LENGTH, SAY_COUNT = 60, timedelta(hours=1), 3
CLOCK = "%A %-d %B at %-I:%M %p"


def _title(item: dict) -> str:
    return item.get("title") or "Untitled"


def _zulu(d) -> str:
    return d.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class Workspace(SectionBase):
    TOOLS = (
        _t("create_event", "add an event to the user's calendar. start and end are times like \"tomorrow at 3pm\" or \"friday 14:30\" (end defaults to one hour later)", "confirm",
           title=str, start=str, end=(str, ""), location=(str, "")),
        _t("delete_event", "delete an upcoming calendar event (the next 60 days), found by its title", "confirm", title=str),
        _t("complete_task", "mark one of the user's tasks as done, found by its title", "act", title=str),
        _t("delete_task", "delete one of the user's tasks, found by its title", "confirm", title=str),
        _t("find_contact", "look a person up in the user's contacts (name, email, phone)", "read", name=str),
    )

    # ---- accounts
    def _accounts(self) -> list:
        if self.ctx.accounts is not None:
            names = list(self.ctx.accounts())
        else:
            try:
                names = [s["id"] for s in self.api("mail.status") if s.get("connected")]      # only WHICH accounts are signed in: no mail is ever read here
            except (SectionError, TypeError, KeyError):
                names = []
        if not names:
            raise SectionError(NO_ACCOUNT)
        return sorted(names, key=lambda n: n != "google")

    def _each(self, method: str, extra: dict) -> list:
        rows, errors = [], []
        for account in self._accounts():
            try:
                rows += [{**r, "account": account} for r in self.api(method, {"provider": account, **extra})]
            except SectionError as e:
                errors.append(str(e))
        if not rows and errors:
            raise SectionError(errors[0])
        return rows

    # ---- resolving
    def _task(self, title: str):
        rows = [t for t in self._each("tasks.list", {}) if not t.get("done")]
        found = pick(title, rows, _title)
        if found.item is not None:
            return found.item, None
        if found.options:
            return None, self.ambiguous(found.options, _title, "task")
        return None, self.missing("a task", title)

    def _event_line(self, e: dict) -> str:
        when = parse_when(e.get("start", ""), self.ctx.now())
        return f"{_title(e)} on {when.strftime(CLOCK)}" if when and not e.get("allDay") else _title(e)

    def _event(self, title: str):
        now = self.ctx.now()
        rows = self._each("cal.list", {"start": _zulu(now), "end": _zulu(now + timedelta(days=EVENT_DAYS))})
        found = pick(title, rows, _title)
        if found.item is not None:
            return found.item, None
        if found.options:
            return None, ToolResult(False, which_one(found.options, self._event_line, "event"))
        return None, self.missing("an event", title)

    def _times(self, start: str, end: str):
        now = self.ctx.now()
        a = parse_when(start, now)
        if a is None:
            raise SectionError("Tell me when it starts, like tomorrow at 3pm.")
        b = parse_when(end, now, default_day=a) if end.strip() else a + DEFAULT_LENGTH
        if b is None or b <= a:
            raise SectionError("The end time must be after the start. Say it like 4pm.")
        return a, b

    # ---- confirmation
    def target(self, tool: str, args: dict) -> Target:
        if tool == "create_event":
            a, _ = self._times(args["start"], args.get("end", ""))
            self._accounts()
            return Target(label=f"{args['title'].strip()} on {a.strftime(CLOCK)}")
        if tool == "delete_event":
            event, problem = self._event(args["title"])
            return Target(label=self._event_line(event), item=event) if event else Target(problem=problem)
        task, problem = self._task(args["title"])
        return Target(label=_title(task), item=task) if task else Target(problem=problem)

    def ask(self, tool: str, args: dict, target: Target) -> str:
        what = {"create_event": "Add the event", "delete_event": "Delete the event", "delete_task": "Delete the task"}[tool]
        return f"{what} {target.label or args.get('title', 'it')}?"

    # ---- tools
    def create_event(self, title: str, start: str, end: str = "", location: str = "") -> ToolResult:
        a, b = self._times(start, end)
        account = self._accounts()[0]
        self.api("cal.create", {"provider": account, "title": title.strip(), "start": a.isoformat(), "end": b.isoformat(), "location": location.strip()})
        return ToolResult(True, f"Added {title.strip()} on {a.strftime(CLOCK)}.")

    def delete_event(self, title: str) -> ToolResult:
        event, problem = self._event(title)
        if event is None:
            return problem
        self.api("cal.delete", {"provider": event["account"], "id": event["id"]})
        return ToolResult(True, f"Deleted {_title(event)}.")

    def complete_task(self, title: str) -> ToolResult:
        task, problem = self._task(title)
        if task is None:
            return problem
        self.api("tasks.done", {"provider": task["account"], "id": task["id"]})
        return ToolResult(True, f"Marked {_title(task)} as done.")

    def delete_task(self, title: str) -> ToolResult:
        task, problem = self._task(title)
        if task is None:
            return problem
        self.api("tasks.delete", {"provider": task["account"], "id": task["id"]})
        return ToolResult(True, f"Deleted the task {_title(task)}.")

    def find_contact(self, name: str) -> ToolResult:
        people = self._each("contacts.list", {"query": name.strip()})
        if not people:
            return ToolResult(True, f"I couldn't find {name.strip()} in your contacts.")
        first = people[0]
        detail = ", ".join(x for x in (first.get("email"), first.get("phone")) if x) or "no email or phone saved"
        rows = "; ".join(f"{p['name'] or 'No name'}: {p.get('email') or '-'}, {p.get('phone') or '-'}" for p in people[:10])
        more = f" I found {count(len(people), 'person', 'people')}." if len(people) > 1 else ""
        return ToolResult(True, f"Contacts: {rows}", f"{first['name'] or name.strip()}: {snippet(detail, 100)}.{more}")
