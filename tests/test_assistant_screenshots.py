import pytest

from assistant.intents import parse


@pytest.mark.parametrize("said,name,arg", [
    ("take a screenshot", "screenshot", ("mode", "full")),
    ("take a screenshot of this window", "screenshot", ("mode", "window")),
    ("capture a region of the screen", "screenshot", ("mode", "region")),
    ("open the screenshot you just saved", "open_screenshot", ("which", "last")),
    ("show me my last screenshot", "open_screenshot", ("which", "last")),
    ("open my screenshots folder", "open_screenshot", ("which", "folder")),
])
def test_screenshot_phrases(said, name, arg):
    intent = parse(said)
    assert intent.name == name
    assert intent.args[arg[0]] == arg[1]


def test_open_screenshot_opens_the_newest_file(tmp_path, monkeypatch):
    import assistant.actions as actions
    older, newer = tmp_path / "a.png", tmp_path / "b.png"
    older.write_bytes(b"x"); newer.write_bytes(b"y")
    import os
    os.utime(older, (1, 1))
    monkeypatch.setattr(actions, "SCREENSHOT_DIR", tmp_path)
    opened = []
    a = actions.Actions.__new__(actions.Actions)
    a._detach = lambda *argv: opened.append(argv) or True
    assert a.open_screenshot("last").ok
    assert opened == [("xdg-open", str(newer))]


def test_open_screenshot_with_none_says_so(tmp_path, monkeypatch):
    import assistant.actions as actions
    monkeypatch.setattr(actions, "SCREENSHOT_DIR", tmp_path)
    a = actions.Actions.__new__(actions.Actions)
    assert not a.open_screenshot("last").ok
