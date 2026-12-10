"""The dataset seed for the next FunctionGemma training run (tools/functiongemma/section_examples.py) must only teach calls NOVA's tools accept."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools" / "functiongemma"))

import gen_dataset  # noqa: E402
from schema import tool_specs  # noqa: E402
from section_examples import EXAMPLES  # noqa: E402

from assistant.sections import SECTION_NAMES  # noqa: E402


def test_every_example_is_a_valid_call_to_a_real_section_tool():
    specs = tool_specs()
    for phrase, tool, args in EXAMPLES:
        assert tool in SECTION_NAMES and phrase.strip() and phrase == phrase.strip()
        gen_dataset.validate(tool, args, specs)


def test_every_new_tool_has_at_least_twelve_distinct_phrasings():
    per_tool = {t: {p for p, tool, _ in EXAMPLES if tool == t} for t in SECTION_NAMES}
    assert {t: len(v) for t, v in per_tool.items() if len(v) < 12} == {}


def test_the_seed_has_hinglish_and_typos():
    phrases = " ".join(p for p, _, _ in EXAMPLES)
    assert all(w in phrases for w in ("karo", "dikhao", "batao", "hata do", "creat a note", "delte"))
