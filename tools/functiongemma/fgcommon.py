"""Shared by training, evaluation and the runtime adapter: how a conversation becomes a prompt, and how the model's call is read back."""
import re

from schema import developer_prompt

CALL_START, CALL_END = "<start_function_call>", "<end_function_call>"
ESC = "<escape>"
_CALL = re.compile(r"<start_function_call>call:(\w+)\{(.*)\}<end_function_call>", re.S)
_ARG = re.compile(r"(\w+):(?:<escape>(.*?)<escape>|(-?\d+(?:\.\d+)?|true|false))(?:,|$)", re.S)


def render(tokenizer, messages: list, generation: bool = False) -> str:
    """The exact text the model sees. `generation` leaves it ready to write the next call."""
    full = [{"role": "developer", "content": developer_prompt()}, *messages]
    return tokenizer.apply_chat_template(full, tokenize=False, add_generation_prompt=generation)


def prompt_for_step(tokenizer, messages: list) -> str:
    """Text for predicting the assistant step that follows `messages` (which end in a user message or a tool result)."""
    return render(tokenizer, messages, generation=messages[-1]["role"] == "user")


def parse_call(text: str):
    """(name, args) from the model's output, or None when it is not one well-formed call. Only the first call is read."""
    m = _CALL.search(text if CALL_END in text else text + CALL_END)
    if not m:
        return None
    args = {}
    body = m.group(2)
    for a in _ARG.finditer(body):
        key, string, literal = a.groups()
        if string is not None:
            args[key] = string.strip()
        elif literal in ("true", "false"):
            args[key] = literal == "true"
        else:
            args[key] = float(literal) if "." in literal else int(literal)
    return m.group(1), args
