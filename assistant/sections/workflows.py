"""Workflows: "list my workflows", "run the workflow Deploy", "how is the workflow doing", "stop the workflow"."""
from assistant.sections.base import SectionBase, SectionError, Target
from assistant.sections.match import count, join_names, pick, snippet
from assistant.toolkit import ToolResult, _t

SAY_COUNT, LOG_TAIL = 5, 5
_STATE = {"running": "is running", "done": "finished", "ok": "finished", "stopped": "was stopped", "failed": "failed"}


def _name(w: dict) -> str:
    return w["name"]


class Workflows(SectionBase):
    TOOLS = (
        _t("list_workflows", "list the user's saved workflows in NOVA", "read"),
        _t("run_workflow", "run one of the user's NOVA workflows (a saved list of steps: open apps, start projects, run commands). name may be part of its name", "confirm", name=str),
        _t("workflow_status", "how the most recent workflow run is going, or how it ended", "read"),
        _t("stop_workflow", "stop the workflow that is running now", "confirm"),
    )
    ASK = {"run_workflow": "Run the workflow {label}?", "stop_workflow": "Stop the workflow {label}?"}

    def _one(self, name: str):
        found = pick(name, self.api("workflows.list"), _name)
        if found.item is not None:
            return found.item, None
        if found.options:
            return None, self.ambiguous(found.options, _name, "workflow")
        return None, self.missing("a workflow", name)

    def _latest(self):
        return self.api("workflows.status", {})

    def target(self, tool: str, args: dict) -> Target:
        if tool == "run_workflow":
            flow, problem = self._one(args["name"])
            return Target(label=_name(flow), item=flow) if flow else Target(problem=problem)
        run = self._latest()
        if not run or run.get("status") != "running":
            return Target(problem=ToolResult(True, "No workflow is running."))
        return Target(label=run["name"], item=run)

    def list_workflows(self) -> ToolResult:
        flows = self.api("workflows.list")
        if not flows:
            return ToolResult(True, "You have no workflows yet.")
        names = [_name(w) for w in flows]
        shown = join_names(names[:SAY_COUNT]) + (f" and {len(names) - SAY_COUNT} more" if len(names) > SAY_COUNT else "")
        full = "; ".join(f"{w['name']}: {snippet(w.get('description', ''), 80)} ({count(len(w.get('steps', [])), 'step')})" for w in flows)
        return ToolResult(True, f"You have {count(len(names), 'workflow')}: {full}", f"You have {count(len(names), 'workflow')}: {shown}.")

    def run_workflow(self, name: str) -> ToolResult:
        flow, problem = self._one(name)
        if flow is None:
            return problem
        self.api("workflows.run", {"id": flow["id"]})
        return ToolResult(True, f"Running {_name(flow)}.")

    def workflow_status(self) -> ToolResult:
        run = self._latest()
        if not run:
            return ToolResult(True, "No workflow has run yet.")
        state = _STATE.get(run.get("status"), f"is {run.get('status')}")
        tail = "; ".join(f"{e.get('level', '')}: {e.get('message', '')}" for e in run.get("log", [])[-LOG_TAIL:])
        return ToolResult(True, f"{run['name']} {state}. Latest steps: {tail}" if tail else f"{run['name']} {state}.", f"{run['name']} {state}.")

    def stop_workflow(self) -> ToolResult:
        run = self._latest()
        if not run or run.get("status") != "running":
            return ToolResult(True, "No workflow is running.")
        if not isinstance(run.get("runId"), int):
            raise SectionError("I couldn't tell which run to stop.")
        self.api("workflows.stop", {"runId": run["runId"]})
        return ToolResult(True, f"Stopping {run['name']}.")
