"""Navigation: "open the notes section" brings NOVA's window to that page."""
from assistant.sections.base import NOT_HERE, SectionBase
from assistant.sections.match import norm, pick
from assistant.toolkit import ToolResult, _t

# page name -> path in the NOVA window (the same paths the sidebar uses)
PAGES = {"home": "/", "notes": "/notes/", "projects": "/projects/", "docker": "/docker/", "workflows": "/workflows/", "mail": "/mail/", "workspace": "/workspace/",
         "web apps": "/webapps/", "meeting": "/meeting/", "music": "/music/", "storage": "/storage/", "assistant": "/assistant/", "settings": "/settings/"}
ALIASES = {"dashboard": "home", "main": "home", "start": "home", "email": "mail", "inbox": "mail", "calendar": "workspace", "tasks": "workspace", "contacts": "workspace",
           "webapps": "web apps", "websites": "web apps", "meetings": "meeting", "player": "music", "disk": "storage", "files": "storage", "preferences": "settings",
           "project": "projects", "note": "notes", "workflow": "workflows", "containers": "docker", "voice assistant": "assistant"}


def page_for(name: str):
    key = norm(name)
    key = ALIASES.get(key, key)
    if key in PAGES:
        return key
    found = pick(key, list(PAGES), lambda p: p)
    return found.item


class Navigation(SectionBase):
    TOOLS = (
        _t("open_section", "bring NOVA's own window to one of its pages: Home, Notes, Projects, Docker, Workflows, Mail, Workspace (calendar and tasks), Web Apps, Meeting, "
           "Music, Storage, Assistant or Settings", "act", name=str),
    )

    def open_section(self, name: str) -> ToolResult:
        page = page_for(name)
        if page is None:
            return ToolResult(False, "I can open Home, Notes, Projects, Docker, Workflows, Mail, Workspace, Web Apps, Meeting, Music, Storage, Assistant or Settings.")
        if self.ctx.navigate is None or not self.ctx.navigate(PAGES[page]):
            return ToolResult(False, NOT_HERE)
        return ToolResult(True, f"Opened {page.title()}.")
