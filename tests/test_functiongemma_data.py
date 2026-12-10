"""The FunctionGemma training data must only ever teach calls NOVA's real tools accept, and the call reader must round-trip the model's format."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools" / "functiongemma"))

import gen_dataset  # noqa: E402
from fgcommon import parse_call  # noqa: E402
from phrasebook import SPECS  # noqa: E402
from schema import developer_prompt, tool_specs  # noqa: E402


@pytest.fixture(scope="module")
def data():
    return gen_dataset.build(per_spec=6, seed=3)


def test_every_real_tool_has_phrasings():
    from assistant.tools import TOOLS
    from section_examples import EXAMPLES            # NOVA's own sections: examples waiting for the next dataset build (see section_examples.py)
    covered = {s.tool for s in SPECS} | {tool for _, tool, _ in EXAMPLES}
    assert {t.name for t in TOOLS} <= covered | {"say", "escalate"}


def test_every_generated_call_matches_a_real_signature(data):
    specs = tool_specs()
    for rows in data.values():
        for ex in rows:
            for m in ex["messages"]:
                if m["role"] == "assistant":
                    call = m["tool_calls"][0]["function"]
                    gen_dataset.validate(call["name"], call["arguments"], specs)


def test_no_sentence_leaks_between_train_and_held_out(data):
    train = {ex["messages"][0]["content"].lower() for ex in data["train"]}
    for split in ("val", "test"):
        assert not train & {ex["messages"][0]["content"].lower() for ex in data[split]}


def test_bad_call_is_rejected():
    with pytest.raises(ValueError):
        gen_dataset.validate("volume_set", {"percent": "40"}, tool_specs())
    with pytest.raises(ValueError):
        gen_dataset.validate("open_app", {}, tool_specs())


def test_the_catalogue_lists_every_tool():
    from assistant.gemma_schema import catalogue_text
    text = catalogue_text()
    for name in tool_specs():
        assert f"\n{name}(" in text


def test_the_prompt_stays_short_and_changes_when_any_tool_changes(monkeypatch):
    """The CPU engine garbles Gemma prompts over 512 tokens, so the tools are learned in training, not listed. The fingerprint tells Nova when the model is stale."""
    from assistant import gemma_schema as g
    before = developer_prompt()
    assert len(before) < 400 and "\nopen_app(" not in before and g.fingerprint() in before
    monkeypatch.setattr(g, "tool_specs", lambda: {**tool_specs(), "brand_new_tool": {"x": (str, g.REQUIRED)}})
    assert g.developer_prompt() != before


@pytest.mark.parametrize("raw,expected", [
    ("<start_function_call>call:open_app{app:<escape>firefox<escape>}<end_function_call>", ("open_app", {"app": "firefox"})),
    ("<start_function_call>call:volume_set{percent:40}<end_function_call>", ("volume_set", {"percent": 40})),
    ("<start_function_call>call:run_command{admin:true,command:<escape>zypper refresh<escape>}<end_function_call>", ("run_command", {"admin": True, "command": "zypper refresh"})),
    ("<start_function_call>call:time{}<end_function_call>", ("time", {})),
    ("<start_function_call>call:say{text:<escape>Hi, there: ok<escape>}", ("say", {"text": "Hi, there: ok"})),
])
def test_parse_call(raw, expected):
    assert parse_call(raw) == expected


def test_parse_call_rejects_prose():
    assert parse_call("Sure, opening it") is None
