"""NOVA's tool catalogue (assistant.tools.TOOLS) as the compact text the fine-tuned FunctionGemma reads, plus the two pseudo-tools the small model needs:

  say(text)          a short spoken reply that needs no tool (greetings, thanks, "I'm going for a shower", "I can't see live prices")
  escalate(question) open-ended knowledge or reasoning a 270M model should not answer itself; NOVA hands it to the AI provider it already has

The training data, the evaluation and the runtime adapter all build their prompt from here, so they can never drift apart. The catalogue is
written one line per tool instead of FunctionGemma's declaration blocks (about 650 tokens instead of 2,600): after fine-tuning the model knows
the tools, and the list only has to remind it of the exact names and argument names."""
import hashlib

from assistant.tools import REQUIRED, TOOLS

_TYPE_NAMES = {str: "", int: ":int", bool: ":bool"}
PSEUDO = {"say": {"text": str}, "escalate": {"question": str}}
HEADER = ("You are Nova, a voice assistant on the user's Linux laptop. Reply with exactly one function call. "
          "Use say for chat that needs no tool and escalate for general-knowledge questions. A name ending in ? is optional. Functions:\n")
SHORT_HEADER = ("You are Nova, a voice assistant on the user's Linux laptop. Reply with exactly one function call from your tools. "
                "Use say for chat that needs no tool and escalate for general-knowledge questions. Tools:")


def _line(name: str, params: dict) -> str:
    parts = [f"{k}{'?' if d is not REQUIRED else ''}{_TYPE_NAMES[kind]}" for k, (kind, d) in params.items()]
    return f"{name}({', '.join(parts)})"


def tool_specs() -> dict:
    """{name: {param: (type, default-or-REQUIRED)}} for every real tool and pseudo-tool: what a call may contain."""
    specs = {t.name: dict(t.params) for t in TOOLS}
    specs.update({name: {k: (v, REQUIRED) for k, v in params.items()} for name, params in PSEUDO.items()})
    return specs


def catalogue_text() -> str:
    """Every tool, one line each (for documentation and tests). It is NOT in the prompt: see developer_prompt."""
    return HEADER + "\n".join(_line(name, params) for name, params in tool_specs().items())


def fingerprint() -> str:
    """Eight hex digits that change whenever any tool's name or arguments change."""
    return hashlib.sha1(catalogue_text().encode()).hexdigest()[:8]


def developer_prompt() -> str:
    """What the model is shown before every request: a short instruction and the fingerprint of its tool list, nothing more. The tools themselves are learned in
    training, so the prompt stays a few dozen tokens: the CPU engine (CTranslate2) garbles Gemma prompts over 512 tokens (the attention window), and a short prompt is
    also much faster. The fingerprint is how Nova knows the model was trained for exactly the tools it has now (assistant/gemma.py)."""
    return f"{SHORT_HEADER} {fingerprint()}"
