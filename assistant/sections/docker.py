"""Docker: "what containers are running", "show the logs of web", "restart the container web", "prune stopped containers"."""
from assistant.sections.base import SectionBase, SectionError, Target
from assistant.sections.match import count, join_names, pick, snippet
from assistant.toolkit import ToolResult, _t

ACTIONS = {"start": ("Started", "start"), "stop": ("Stopped", "stop"), "restart": ("Restarted", "restart")}
PRUNES = {"containers": "stopped containers", "images": "unused images"}
SAY_COUNT, LOG_LINES_MIN, LOG_LINES_MAX, LOG_CHARS = 5, 5, 200, 1400
_ACTION_WORDS = {"stop": "Stop", "restart": "Restart", "start": "Start"}


def _name(c: dict) -> str:
    return c["name"]


class Docker(SectionBase):
    TOOLS = (
        _t("list_containers", "the Docker containers on this computer: the running ones, or all of them with show_all=true", "read", show_all=(bool, False)),
        _t("container_logs", "the last lines a Docker container printed (lines 5-200, default 50). name may be part of the container's name", "read", name=str, lines=(int, 50)),
        _t("container_action", "start, stop or restart a Docker container (action: start, stop or restart). name may be part of the container's name", "confirm", action=str, name=str),
        _t("prune_docker", "remove stopped Docker containers (what=containers) or unused images (what=images)", "confirm", what=str),
    )

    def _containers(self, everything: bool) -> list:
        if everything:
            data = self.api("docker.overview")
        else:
            data = self.api("docker.ps")
        if data.get("status") != "ok":
            raise SectionError(data.get("message") or "Docker isn't available.")
        return data["containers"]

    def _one(self, name: str, everything: bool):
        found = pick(name, self._containers(everything), _name)
        if found.item is not None:
            return found.item, None
        if found.options:
            return None, self.ambiguous(found.options, _name, "container")
        return None, self.missing("a container", name)

    def asks_first(self, tool: str, args: dict) -> bool:
        return not (tool == "container_action" and args.get("action") == "start")       # starting loses nothing; stopping and restarting interrupt work

    def target(self, tool: str, args: dict) -> Target:
        if tool != "container_action":
            return Target()
        if args["action"] not in ACTIONS:
            return Target(problem=ToolResult(False, "I can start, stop or restart a container."))
        box, problem = self._one(args["name"], everything=args["action"] == "start")
        return Target(label=_name(box), item=box) if box else Target(problem=problem)

    def ask(self, tool: str, args: dict, target: Target) -> str:
        if tool == "prune_docker":
            return f"Remove {PRUNES.get(args.get('what'), 'those')}?"
        return f"{_ACTION_WORDS.get(args.get('action'), 'Change')} the container {target.label or args.get('name', 'it')}?"

    # ---- tools
    def list_containers(self, show_all: bool = False) -> ToolResult:
        boxes = self._containers(show_all)
        if show_all:
            running = [c for c in boxes if c.get("state") == "running"]
            stopped = len(boxes) - len(running)
            rows = "; ".join(f"{c['name']} ({c.get('state', '?')}, {c.get('image', '')})" for c in boxes[:30])
            return ToolResult(True, f"{len(running)} running, {stopped} stopped. Containers: {rows}" if boxes else "There are no containers.",
                              f"{len(running)} running and {stopped} stopped." if boxes else "There are no containers.")
        if not boxes:
            return ToolResult(True, "No containers are running.")
        names = [c["name"] for c in boxes]
        shown = join_names(names[:SAY_COUNT]) + (f" and {len(names) - SAY_COUNT} more" if len(names) > SAY_COUNT else "")
        rows = "; ".join(f"{c['name']} ({c.get('status', '')}, {c.get('image', '')})" for c in boxes)
        verb = "is" if len(boxes) == 1 else "are"
        return ToolResult(True, f"{count(len(boxes), 'container')} running: {rows}.", f"{count(len(boxes), 'container')} {verb} running: {shown}.")

    def container_logs(self, name: str, lines: int = 50) -> ToolResult:
        box, problem = self._one(name, everything=True)
        if box is None:
            return problem
        want = max(LOG_LINES_MIN, min(int(lines), LOG_LINES_MAX))
        text = self.api("docker.logs", {"id": box["id"], "tail": want}).get("text", "")
        rows = [r for r in text.splitlines() if r.strip()][-want:]
        if not rows:
            return ToolResult(True, f"{_name(box)} has printed nothing yet.")
        body = "\n".join(rows)
        return ToolResult(True, f"Last {count(len(rows), 'line')} of {_name(box)}: {body[-LOG_CHARS:]}", f"{_name(box)}'s last line: {snippet(rows[-1], 120)}")

    def container_action(self, action: str, name: str) -> ToolResult:
        verb = action.strip().lower()
        if verb not in ACTIONS:
            raise SectionError("I can start, stop or restart a container.")
        box, problem = self._one(name, everything=verb == "start")
        if box is None:
            return problem
        self.api("docker.action", {"action": ACTIONS[verb][1], "id": box["id"]})
        return ToolResult(True, f"{ACTIONS[verb][0]} {_name(box)}.")

    def prune_docker(self, what: str) -> ToolResult:
        kind = what.strip().lower()
        if kind not in PRUNES:
            raise SectionError("I can remove stopped containers or unused images.")
        done = self.api("docker.prune", {"what": kind})
        return ToolResult(True, done.get("message") or "Cleaned up.")
