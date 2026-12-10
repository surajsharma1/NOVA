"""What every NOVA section shares: the adapter that tools talk to, and the rules it enforces for all of them.

A section (notes, docker, meeting…) is a small class with `TOOLS` (its declarations) and one method per tool, named like the tool. It reaches NOVA only
through `Context.call`, which is the Dispatcher the pages use (core.api): the assistant and the UI therefore share ONE code path, and only the
methods a section names can ever be called (never mail, vault or secret ones). Nothing here talks to a database or starts a service."""
import logging
from dataclasses import dataclass, field
from datetime import datetime
from typing import Callable, Optional

from assistant.sections.match import brief, which_one
from assistant.toolkit import ToolResult

log = logging.getLogger("nova.sections")
LOCKED_SAY = "NOVA is locked, so I can't do that. Unlock it first."
NOT_HERE = "That only works inside the NOVA app."
FAILED = "That didn't work."
MAX_TEXT = 1500


class SectionError(Exception):
    """A plain-language reason (safe to say aloud) why a section tool could not do its job."""


@dataclass(frozen=True)
class Context:
    call: Callable                                  # call(method, payload) -> {"ok", "data" | "error"}   (core.bridge.Dispatcher.call)
    locked: Callable = lambda: ""                   # "" when NOVA is open, else the reason it is locked
    navigate: Optional[Callable] = None             # navigate(path) -> bool: bring the main window to a page
    now: Callable = lambda: datetime.now().astimezone()
    accounts: Optional[Callable] = None             # () -> ["google", "microsoft"]: signed-in calendar accounts (default: asked from the Mail page's status)


@dataclass(frozen=True)
class Target:
    """The thing a risky tool will act on, found BEFORE asking for the yes: `label` goes into the question, `problem` (not found / which one?) replaces it."""
    label: str = ""
    problem: Optional[ToolResult] = None
    item: object = field(default=None, compare=False)


class SectionBase:
    TOOLS: tuple = ()
    ASK: dict = {}                                  # confirm tool -> the question read back ("Delete the note {label}?")

    def __init__(self, ctx: Context):
        self.ctx = ctx

    # ---- talking to NOVA's own engine
    def api(self, method: str, payload: Optional[dict] = None):
        res = self.ctx.call(method, payload or {})
        if res.get("ok"):
            return res.get("data")
        if res.get("locked"):
            raise SectionError(LOCKED_SAY)
        raise SectionError(str(res.get("error") or FAILED).rstrip(".") + ".")

    # ---- risky tools
    def target(self, tool: str, args: dict) -> Target:
        return Target()

    def asks_first(self, tool: str, args: dict) -> bool:
        return any(t.name == tool and t.risk == "confirm" for t in self.TOOLS)

    def ask(self, tool: str, args: dict, target: Target) -> str:
        return self.ASK.get(tool, f"Do {tool}?").format(label=target.label or "it", **{k: v for k, v in args.items() if k != "label"})

    # ---- helpers for the sections
    @staticmethod
    def ambiguous(options, label, noun: str) -> ToolResult:
        text = which_one(options, label, noun)
        return ToolResult(False, text)

    @staticmethod
    def missing(noun: str, query: str) -> ToolResult:
        return ToolResult(False, f"I couldn't find {noun} called {query}.")


class Sections:
    """The adapter the Toolbox delegates to. Never raises; refuses everything while NOVA is locked."""

    def __init__(self, ctx: Context, classes):
        self._ctx = ctx
        self._by_tool = {t.name: cls for cls in classes for t in cls.TOOLS}
        self._made: dict = {}

    def has(self, name: str) -> bool:
        return name in self._by_tool

    def _section(self, name: str) -> SectionBase:
        cls = self._by_tool[name]
        if cls not in self._made:
            self._made[cls] = cls(self._ctx)                 # built on first use: an unused section costs nothing
        return self._made[cls]

    def call(self, name: str, args: dict) -> ToolResult:
        if name not in self._by_tool:
            return ToolResult(False, f"there is no tool called {name}")
        if self._ctx.locked():
            return ToolResult(False, LOCKED_SAY)
        try:
            return self._finish(getattr(self._section(name), name)(**args))
        except SectionError as e:
            return ToolResult(False, str(e))
        except Exception:                                   # noqa: BLE001 — a section must never take the assistant down
            log.exception("section tool %s failed", name)
            return ToolResult(False, FAILED)

    @staticmethod
    def _finish(r: ToolResult) -> ToolResult:
        return ToolResult(r.ok, r.text[:MAX_TEXT], brief(r.spoken or r.text))

    # ---- confirmation (see Toolbox.asks_first / preflight / describe)
    def asks_first(self, name: str, args: dict) -> bool:
        return name in self._by_tool and self._section(name).asks_first(name, args)

    def preflight(self, name: str, args: dict):
        """None when the tool may go ahead and be confirmed; otherwise the ToolResult to give instead (locked, not found, which one?)."""
        if name not in self._by_tool:
            return None
        if self._ctx.locked():
            return ToolResult(False, LOCKED_SAY)
        try:
            problem = self._section(name).target(name, args).problem
            return self._finish(problem) if problem else None
        except SectionError as e:
            return ToolResult(False, str(e))
        except Exception:                                   # noqa: BLE001
            log.exception("section preflight %s failed", name)
            return ToolResult(False, FAILED)

    def describe(self, name: str, args: dict) -> str:
        section = self._section(name)
        try:
            return section.ask(name, args, section.target(name, args))
        except Exception:                                   # noqa: BLE001 — a question must always be askable
            return section.ask(name, args, Target())
