"""The real calendar / mail / notes / reminders objects the assistant uses, built from NOVA's own database and keyring. Never raises: if anything is missing
the assistant simply starts without that ability."""
import webbrowser

from assistant import log


def default_services() -> dict:
    try:
        from assistant.embed import shared
        from assistant.memory import Memory
        from assistant.office import Office
        from assistant.reminders import Reminders
        from assistant.semantic import SemanticRouter
        from core.db import Database
        from core.mail import MailService
        from core.notes import NoteStore
        from core.secrets import SecretStore
        from core.settings import Settings
        from core.workspace import Workspace
        db = Database()
        mail = MailService(Settings(db), SecretStore(), open_url=lambda u: webbrowser.open(u) if u.startswith("https://") else None)
        embedder = shared()
        return {"office": Office(mail, Workspace(mail)), "memory": Memory(NoteStore(db), db, embedder), "reminders": Reminders(db), "semantic": SemanticRouter(embedder), "settings": Settings(db)}
    except Exception:                                    # noqa: BLE001 — the assistant works without these
        log.get().exception("calendar, mail and memory abilities are unavailable")
        return {}


def make_sections(dispatcher, navigate=None):
    """The adapter that lets Nova use NOVA's own pages (notes, projects, docker, workflows, meeting, music, settings, calendar tasks) through the SAME handlers
    the pages call. `dispatcher` is core.bridge.Dispatcher; `navigate(path)` brings the main window to a page (it may be called from the voice thread).
    Cheap and lazy: it builds nothing but the adapter, and never raises (None means the assistant simply has no section tools)."""
    try:
        from assistant.sections import build_sections
        gate = getattr(dispatcher, "gate", None)
        return build_sections(dispatcher.call, locked=(lambda: gate("notes.list") or "") if gate else None, navigate=navigate)
    except Exception:                                    # noqa: BLE001 — the assistant works without these
        log.get().exception("NOVA's section tools are unavailable")
        return None
