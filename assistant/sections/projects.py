"""Projects: "list my projects", "start my project Foo", "pin the website project"."""
from assistant.sections.base import SectionBase
from assistant.sections.match import count, join_names, pick
from assistant.toolkit import ToolResult, _t

SAY_COUNT = 5


class Projects(SectionBase):
    TOOLS = (
        _t("list_projects", "list the user's saved projects in NOVA (pinned first)", "read"),
        _t("start_project", "start one of the user's NOVA projects: opens its editor and runs its saved terminal commands. name may be part of the project's name", "act", name=str),
        _t("pin_project", "pin a NOVA project to the top (pinned=false unpins it)", "act", name=str, pinned=(bool, True)),
    )

    def _one(self, name: str):
        found = pick(name, self.api("projects.list"), lambda p: p["name"])
        if found.item is not None:
            return found.item, None
        if found.options:
            return None, self.ambiguous(found.options, lambda p: p["name"], "project")
        return None, self.missing("a project", name)

    def list_projects(self) -> ToolResult:
        projects = self.api("projects.list")
        if not projects:
            return ToolResult(True, "You have no projects yet.")
        names = [p["name"] for p in projects]
        shown = join_names(names[:SAY_COUNT]) + (f" and {len(names) - SAY_COUNT} more" if len(names) > SAY_COUNT else "")
        full = "; ".join(f"{p['name']}{' (pinned)' if p['pinned'] else ''}: {p['folder']}" for p in projects)
        return ToolResult(True, f"You have {count(len(names), 'project')}: {full}.", f"You have {count(len(names), 'project')}: {shown}.")

    def start_project(self, name: str) -> ToolResult:
        project, problem = self._one(name)
        if project is None:
            return problem
        done = self.api("projects.start", {"id": project["id"]})
        bad = [s for s in done.get("steps", []) if not s.get("ok")]
        if not bad:
            warn = f" {done['warnings'][0]}." if done.get("warnings") else ""
            return ToolResult(True, f"Started {project['name']}.{warn}")
        why = "; ".join(f"{s['what']}: {s.get('error', 'failed')}" for s in bad)
        return ToolResult(False, f"{project['name']} didn't start fully. {why}", f"{project['name']} didn't start fully: {bad[0].get('error', 'something failed')}")

    def pin_project(self, name: str, pinned: bool = True) -> ToolResult:
        project, problem = self._one(name)
        if project is None:
            return problem
        self.api("projects.setPinned", {"id": project["id"], "pinned": bool(pinned)})
        return ToolResult(True, f"{'Pinned' if pinned else 'Unpinned'} {project['name']}.")
