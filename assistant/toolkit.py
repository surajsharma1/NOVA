"""The small building blocks every tool declaration shares (kept apart so assistant.tools and assistant.sections can both use them without importing each other)."""
from dataclasses import dataclass

REQUIRED = object()


@dataclass(frozen=True)
class Tool:
    name: str
    doc: str
    params: dict            # {name: (type, default or REQUIRED)}
    risk: str               # read | act | confirm


@dataclass(frozen=True)
class ToolResult:
    ok: bool
    text: str               # full detail: what the AI reads
    spoken: str = ""        # shorter wording for speaking aloud when it differs (defaults to text)


def _t(tool_name, doc, risk, /, **params):
    return Tool(tool_name, doc, {k: (v if isinstance(v, tuple) else (v, REQUIRED)) for k, v in params.items()}, risk)
