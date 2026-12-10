"""NOVA's own sections as assistant tools (notes, projects, docker, workflows, meeting, music, storage, settings, calendar tasks, navigation).

ADDING A SECTION (for example Mail): write assistant/sections/mail.py with a `SectionBase` subclass that has `TOOLS = (_t(...), ...)` and one method per tool
named like the tool (see notes.py), import it below and append it to SECTION_CLASSES. Nothing else needs to change: the tool catalogue, the confirmation
rules, the lock check, the agent's instructions and the Toolbox all read this list. Add its phrases to assistant/section_intents.py and its training
examples to tools/functiongemma/section_examples.py."""
from assistant.sections.base import LOCKED_SAY, NOT_HERE, Context, Sections, SectionBase, SectionError, Target
from assistant.sections.docker import Docker
from assistant.sections.mail import Mail
from assistant.sections.meeting import Meeting
from assistant.sections.music import Music
from assistant.sections.navigation import Navigation
from assistant.sections.notes import Notes
from assistant.sections.projects import Projects
from assistant.sections.settings import Settings
from assistant.sections.storage import Storage
from assistant.sections.workflows import Workflows
from assistant.sections.workspace import Workspace

SECTION_CLASSES = (Notes, Projects, Docker, Workflows, Meeting, Music, Storage, Settings, Workspace, Navigation, Mail)
SECTION_TOOLS = tuple(t for cls in SECTION_CLASSES for t in cls.TOOLS)
SECTION_NAMES = frozenset(t.name for t in SECTION_TOOLS)
ASK_FIRST = frozenset(t.name for t in SECTION_TOOLS if t.risk == "confirm")        # always read back and confirmed (a few decide per call: see SectionBase.asks_first)
# Changes that are harmless to repeat or undo, so they never wait for a yes; every other section tool that changes something does after outside text was read.
TAINT_EXEMPT = frozenset({"open_section", "music_command"})
CHANGES_NEED_YES_AFTER_READING = frozenset(t.name for t in SECTION_TOOLS if t.risk != "read") - TAINT_EXEMPT
# Tools whose answers carry text somebody else may have written (a note pasted from a web page, a container's log, an invited meeting's title): after reading
# one of these the agent may not change anything without a spoken yes, exactly as after reading a web page.
UNTRUSTED_SECTION_TOOLS = frozenset({"read_note", "list_notes", "container_logs", "last_meeting_summary", "find_contact", "read_email", "search_mail", "mail_summary"})


def build_sections(call, locked=None, navigate=None, now=None, accounts=None) -> Sections:
    """The adapter over NOVA's engine. `call(method, payload)` is core.bridge.Dispatcher.call; `locked()` returns why NOVA is locked ("" when it is open)."""
    kwargs = {k: v for k, v in (("locked", locked), ("navigate", navigate), ("now", now), ("accounts", accounts)) if v is not None}
    return Sections(Context(call=call, **kwargs), SECTION_CLASSES)
