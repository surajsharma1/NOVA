"""Shortcut tidying, spoken shortcuts, whole-answer speech and "close" as a goodbye."""
import pytest

from assistant.listener import is_dismissal
from assistant.llm import clean_for_speech, tidy_shortcuts
from assistant.tts import speech_text


@pytest.mark.parametrize("written,tidy", [("press {Ctrl} + {W}", "press Ctrl+W"), ("use [Alt+F4] now", "use Alt+F4 now"), ("<Ctrl>+<Shift>+T reopens", "Ctrl+Shift+T reopens"),
                                          ("then <Esc>", "then Esc"), ("5 + 3 is 8", "5 + 3 is 8"), ("plain Ctrl+W", "plain Ctrl+W")])
def test_shortcuts_lose_their_brackets_and_sums_are_left_alone(written, tidy):
    assert tidy_shortcuts(written) == tidy


def test_shortcuts_are_spoken_as_keys():
    assert speech_text("Press Ctrl+Shift+T to reopen.") == "Press, control shift T, to reopen."
    assert "plus" not in speech_text(clean_for_speech("Press {Ctrl}+{W}."))


def test_a_long_answer_is_kept_whole_and_steps_stay_on_their_own_lines():
    text = "\n".join(f"{i}. Do the thing number {i} carefully and then move on to the next one." for i in range(1, 15))
    out = clean_for_speech(text)
    assert out.count("\n") == 13 and out.endswith("next one.") and len(out) > 420


@pytest.mark.parametrize("phrase", ["close", "Close.", "close it", "close the assistant", "close the AI assistant"])
def test_close_on_its_own_says_goodbye_to_the_assistant(phrase):
    assert is_dismissal(phrase)
