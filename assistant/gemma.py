"""Nova's tool-calling brain: the fine-tuned FunctionGemma (270M, int8, runs on the CPU with CTranslate2 like Whisper does).

It plays the part of the AI provider inside assistant.agent.Agent: `complete(messages)` returns what the agent expects, {"tool": ..., "args": ...} or
{"say": ...}. So everything the agent already does stays in force: arguments are validated by Toolbox.prepare, tools that change things follow the
confirmation rules, and text read from outside is still untrusted. The model only chooses; it never touches the computer.

  tool call   -> {"tool", "args"}                       (one tool per step, then it reads the result and chooses the next)
  say(text)   -> {"say": text}                          (a short spoken reply)
  escalate(q) -> handed to the AI provider (`fallback`) with the whole conversation: open-ended questions are not for a 270M model
Anything the model cannot do (no valid call, a tool error it has to recover from, the agent asking it to try again) goes to the fallback as well, so
a mistake of the small model costs one slower answer, never a wrong action. Without a fallback Nova says so plainly."""
from __future__ import annotations

import json
import os
import re
import threading
import weakref
from pathlib import Path

from assistant import log
from assistant.gemma_schema import developer_prompt

ROOT = Path(__file__).resolve().parents[1]
MODEL_NAME = "nova-functiongemma-v5-ct2"
PROMPT_FILE = "developer_prompt.txt"                 # the catalogue the model was trained with: if the tools change, the model must be retrained
MAX_NEW_TOKENS = 160
THREADS = 2
END_CALL = "<end_function_call>"
_RESULT = re.compile(r"^TOOL RESULT \((\w+), (ok|failed)\): (.*)$", re.S)
_ERROR = re.compile(r"^TOOL ERROR: (.*?)\. Use a different tool or answer\.$", re.S)
_CALL = re.compile(r"<start_function_call>call:(\w+)\{(.*)\}<end_function_call>", re.S)
_ARG = re.compile(r"(\w+):(?:<escape>(.*?)<escape>|(-?\d+(?:\.\d+)?|true|false))(?:,|$)", re.S)
NO_AI = "I can't work that out without an AI service, and none is set up."


def model_dir() -> Path:
    return Path(os.environ.get("NOVA_GEMMA_DIR") or ROOT / "models" / MODEL_NAME)


def available() -> bool:
    d = model_dir()
    return os.environ.get("NOVA_BRAIN", "").lower() != "api" and all((d / f).is_file() for f in ("model.bin", "tokenizer.json", PROMPT_FILE))


def _value(v) -> str:
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return str(v)
    return f"<escape>{v}<escape>"


def call_text(name: str, args: dict) -> str:
    """How the model wrote its own calls in training: arguments in alphabetical order."""
    return f"<start_function_call>call:{name}{{{','.join(f'{k}:{_value(args[k])}' for k in sorted(args))}}}{END_CALL}"


def parse_call(text: str):
    """(name, args) from the model's output, or None when it is not one well-formed call."""
    m = _CALL.search(text if END_CALL in text else text + END_CALL)
    if not m:
        return None
    args = {}
    for a in _ARG.finditer(m.group(2)):
        key, string, literal = a.groups()
        if string is not None:
            args[key] = string.strip()
        elif literal in ("true", "false"):
            args[key] = literal == "true"
        else:
            args[key] = float(literal) if "." in literal else int(literal)
    return m.group(1), args


def conversation(messages: list):
    """(prompt text, ok): the model's view of the agent's messages for the CURRENT request. ok is False when the exchange holds anything the model
    was never trained on (a retry request, a nudge to check first): those go to the AI provider."""
    last_user = max((i for i, m in enumerate(messages) if m["role"] == "user" and not (_RESULT.match(m["content"]) or m["content"].startswith("TOOL ERROR"))), default=None)
    if last_user is None:
        return "", False
    body = f"<bos><start_of_turn>developer\n{developer_prompt()}<end_of_turn>\n<start_of_turn>user\n{messages[last_user]['content'].strip()}<end_of_turn>\n<start_of_turn>model\n"
    name = None
    for m in messages[last_user + 1:]:
        if m["role"] == "assistant":
            try:
                obj = json.loads(m["content"])
                name, args = obj["tool"], obj.get("args") or {}
                body += call_text(name, args)
            except (ValueError, KeyError, TypeError):
                return "", False
        else:
            r = _RESULT.match(m["content"])
            if r is None or r.group(1) != name:
                return "", False                                  # a tool error or a nudge: the stronger model decides what to do next
            text = r.group(3) if r.group(2) == "ok" else f"FAILED: {r.group(3)}"
            body += f"<start_function_response>response:{name}{{value:<escape>{text}<escape>}}<end_function_response>"
    return body, True


# Writing a summary of what a tool just read is language work, not tool choice: the AI provider does it (the 270M model would repeat or garble the text).
_SUMMARY = re.compile(r"\b(?:summar\w*|gist|tl;?dr|what (?:does|did) (?:it|that|the \w+) say|what(?:'s| is) (?:it|that|the \w+) about|explain|brief me|sum up)\b", re.I)
_READS = frozenset({"read_email", "read_note", "last_meeting_summary", "read_file", "read_page"})


def wants_summary(messages: list) -> bool:
    """True when the request asks for a summary and the last thing that happened is a successful read of the thing to summarise."""
    last = messages[-1]["content"] if messages else ""
    r = _RESULT.match(last)
    if not r or r.group(2) != "ok" or r.group(1) not in _READS:
        return False
    asked = [m["content"] for m in messages if m["role"] == "user" and not (_RESULT.match(m["content"]) or m["content"].startswith("TOOL ERROR"))]
    return bool(asked) and bool(_SUMMARY.search(asked[-1]))


_brains = weakref.WeakSet()


def release_all() -> int:
    """Free every loaded Nova model (the conversation is over); the next request loads it again. Returns how many were loaded."""
    return sum(1 for b in list(_brains) if b.unload())


class GemmaBrain:
    def __init__(self, fallback=None, directory: Path | None = None, generator=None, tokenizer=None, enabled=lambda: True):
        self._fallback, self._dir = fallback, directory or model_dir()
        self._enabled = enabled                                         # Assistant settings: "AI provider only" switches the small model off
        self.source = "Nova model"                                      # who made the last choice, for the step trace
        self._gen, self._tok = generator, tokenizer
        self._injected = generator is not None                        # a generator handed in (tests) is not ours to drop
        self._lock = threading.Lock()
        self._stale = False
        _brains.add(self)

    def unload(self) -> bool:
        with self._lock:
            if self._injected or self._gen is None:
                return False
            self._gen = self._tok = None
        log.get().info("the Nova model was released")
        return True

    def _load(self) -> bool:
        if self._gen is not None:
            return True
        if self._stale:
            return False
        try:
            if (self._dir / PROMPT_FILE).read_text() != developer_prompt():
                log.get().warning("the tools changed since the Nova model was trained: using the AI provider until it is retrained")
                self._stale = True
                return False
            import ctranslate2
            from tokenizers import Tokenizer
            self._tok = Tokenizer.from_file(str(self._dir / "tokenizer.json"))
            self._gen = ctranslate2.Generator(str(self._dir), device="cpu", compute_type="int8", intra_threads=THREADS)
            return True
        except Exception:                                          # noqa: BLE001 — a missing or damaged model must never stop Nova answering
            log.get().exception("could not load the Nova model")
            self._stale = True
            return False

    def _generate(self, prompt: str) -> str:
        ids = self._tok.encode(prompt, add_special_tokens=False).tokens
        with self._lock:
            out = self._gen.generate_batch([ids], max_length=MAX_NEW_TOKENS, sampling_topk=1, end_token=[END_CALL], include_prompt_in_result=False)
        return self._tok.decode(out[0].sequences_ids[0], skip_special_tokens=False)

    def _delegate(self, messages: list) -> str:
        self.source = getattr(self._fallback, "name", None) or "AI provider"
        if self._fallback is None:
            return json.dumps({"say": NO_AI})
        return self._fallback.complete(messages)

    def complete(self, messages: list) -> str:
        self.source = "Nova model"
        prompt, ok = conversation(messages)
        if not self._enabled() or not ok or (self._fallback is not None and wants_summary(messages)) or not self._load():
            return self._delegate(messages)
        try:
            call = parse_call(self._generate(prompt))
        except Exception:                                          # noqa: BLE001
            log.get().exception("the Nova model failed")
            call = None
        if call is None:
            log.get().info("the Nova model gave no usable call: asking the AI provider")
            return self._delegate(messages)
        name, args = call
        log.get().info("nova model: %s %s", name, args)
        if name == "say":
            return json.dumps({"say": str(args.get("text", "")).strip() or "Done"})
        if name == "escalate":
            return self._delegate(messages)
        return json.dumps({"tool": name, "args": args})
