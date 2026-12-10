"""Notes: "list my notes", "create a note called X with Y", "add to the budget note", "pin the shopping note", "delete the old note"."""
from assistant.sections.base import SectionBase, SectionError, Target
from assistant.sections.match import count, join_names, pick, snippet
from assistant.toolkit import ToolResult, _t

MAX_LIST, SAY_LATEST, MAX_BODY_SPOKEN, MAX_BODY_READ = 15, 3, 160, 1400
MAX_NEW_BODY = 20_000


def _title(n: dict) -> str:
    return n.get("title") or "Untitled"


class Notes(SectionBase):
    TOOLS = (
        _t("list_notes", "list the user's notes in NOVA (newest first); query (optional) keeps only notes containing that text", "read", query=(str, "")),
        _t("read_note", "read one of the user's notes in NOVA by its title (a part of the title is enough)", "read", title=str),
        _t("create_note", "create a new note in NOVA with a title and optional text", "act", title=str, content=(str, "")),
        _t("append_to_note", "add text to the end of an existing note in NOVA, found by its title", "act", title=str, content=str),
        _t("pin_note", "pin a note in NOVA to the top of the list (pinned=false unpins it)", "act", title=str, pinned=(bool, True)),
        _t("delete_note", "delete a note in NOVA, found by its title (cannot be undone)", "confirm", title=str),
    )
    ASK = {"delete_note": "Delete the note {label}? This can't be undone."}

    def _all(self, query: str = "") -> list:
        return self.api("notes.list", {"query": query, "limit": 0})

    def _one(self, title: str):
        notes = self._all()
        found = pick(title, notes, _title)
        if found.item is not None:
            return found.item, None
        if found.options:
            return None, self.ambiguous(found.options, _title, "note")
        return None, self.missing("a note", title)

    def target(self, tool: str, args: dict) -> Target:
        note, problem = self._one(args["title"])
        return Target(label=_title(note), item=note) if note else Target(problem=problem)

    # ---- tools
    def list_notes(self, query: str = "") -> ToolResult:
        notes = self._all(query.strip())
        about = f" about {query.strip()}" if query.strip() else ""
        if not notes:
            return ToolResult(True, f"You have no notes{about}.")
        latest = [_title(n) for n in notes[:SAY_LATEST]]
        spoken = f"You have {count(len(notes), 'note')}{about}. The latest {'is' if len(latest) == 1 else 'are'} {join_names(latest)}."
        rows = "; ".join(f"{_title(n)}{' (pinned)' if n.get('pinned') else ''}: {snippet(n.get('preview', ''), 60)}" for n in notes[:MAX_LIST])
        more = f" And {len(notes) - MAX_LIST} more." if len(notes) > MAX_LIST else ""
        return ToolResult(True, f"{spoken} Notes: {rows}.{more}", spoken)

    def read_note(self, title: str) -> ToolResult:
        note, problem = self._one(title)
        if note is None:
            return problem
        body = self.api("notes.get", {"id": note["id"]}).get("body", "")
        if not body.strip():
            return ToolResult(True, f"{_title(note)} is empty.")
        return ToolResult(True, f"Note {_title(note)}: {snippet(body, MAX_BODY_READ)}", f"{_title(note)} says: {snippet(body, MAX_BODY_SPOKEN)}")

    def create_note(self, title: str, content: str = "") -> ToolResult:
        if len(content) > MAX_NEW_BODY:
            raise SectionError("That note is too long for me to type in. Paste it in the Notes page.")
        self.api("notes.create", {"title": title.strip(), "body": content.strip()})
        return ToolResult(True, f"Created the note {title.strip()}.")

    def append_to_note(self, title: str, content: str) -> ToolResult:
        if not content.strip():
            raise SectionError("Tell me what to add.")
        note, problem = self._one(title)
        if note is None:
            return problem
        old = self.api("notes.get", {"id": note["id"]}).get("body", "")
        joined = (old.rstrip("\n") + "\n" if old.strip() else "") + content.strip()
        self.api("notes.update", {"id": note["id"], "title": note["title"], "body": joined})
        return ToolResult(True, f"Added that to {_title(note)}.")

    def pin_note(self, title: str, pinned: bool = True) -> ToolResult:
        note, problem = self._one(title)
        if note is None:
            return problem
        self.api("notes.setPinned", {"id": note["id"], "pinned": bool(pinned)})
        return ToolResult(True, f"{'Pinned' if pinned else 'Unpinned'} {_title(note)}.")

    def delete_note(self, title: str) -> ToolResult:
        note, problem = self._one(title)
        if note is None:
            return problem
        self.api("notes.delete", {"id": note["id"]})
        return ToolResult(True, f"Deleted {_title(note)}.")
