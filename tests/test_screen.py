from pathlib import Path
from types import SimpleNamespace

import pytest

from assistant.actions import Actions
from assistant.apps import AppIndex
from assistant.intents import parse
from assistant.screen import ScreenGuide, Word, describe_position, find_target, parse_tsv

HEADER = "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext\n"


def tsv(words, w=1920, h=1080):
    rows = [f"1\t1\t0\t0\t0\t0\t0\t0\t{w}\t{h}\t-1\t"]
    for i, (text, x, y, ww, hh, conf) in enumerate(words):
        rows.append(f"5\t1\t1\t1\t1\t{i + 1}\t{x}\t{y}\t{ww}\t{hh}\t{conf}\t{text}")
    return HEADER + "\n".join(rows) + "\n"


def test_parse_tsv_keeps_confident_words_and_the_page_size():
    words, size = parse_tsv(tsv([("Save", 100, 50, 60, 20, 95), ("junk", 5, 5, 5, 5, 10), ("", 1, 1, 1, 1, 90), ("File", 10, 10, 40, 20, 88)]))
    assert size == (1920, 1080) and [w.text for w in words] == ["Save", "File"]


def test_parse_tsv_survives_garbage():
    assert parse_tsv("") == ([], (0, 0)) and parse_tsv("nonsense\nrows") == ([], (0, 0))


@pytest.mark.parametrize("cx,cy,where", [(100, 50, "at the top left"), (960, 50, "at the top"), (1800, 50, "at the top right"), (100, 540, "on the left"),
                                         (960, 540, "in the middle"), (1800, 540, "on the right"), (100, 1000, "at the bottom left"), (960, 1000, "at the bottom"), (1800, 1000, "at the bottom right")])
def test_describe_position(cx, cy, where):
    assert describe_position(cx, cy, 1920, 1080) == where


def test_find_target_matches_phrases_and_ignores_case_and_punctuation():
    words = [Word("File", 10, 10, 40, 20, 90), Word("Edit", 60, 10, 40, 20, 90), Word("Save", 900, 500, 60, 20, 95), Word("As...", 970, 500, 50, 20, 80)]
    assert find_target(words, "save as")[0].text == "Save"
    assert find_target(words, "edit")[0].text == "Edit"
    assert find_target(words, "zebra") is None


def test_find_target_allows_a_small_misreading_but_not_a_different_word():
    assert find_target([Word("Settings", 10, 10, 80, 20, 70)], "setings") is not None
    assert find_target([Word("Settle", 10, 10, 80, 20, 70)], "settings") is None


def test_find_target_prefers_the_most_confident_of_several():
    best = find_target([Word("Save", 10, 10, 40, 20, 60), Word("Save", 500, 500, 40, 20, 96)], "save")
    assert best[0].left == 500


class FakeRun:
    def __init__(self, ocr, shot_ok=True):
        self.ocr, self.shot_ok, self.calls = ocr, shot_ok, []

    def __call__(self, argv, **kw):
        self.calls.append(argv)
        if "spectacle" in argv[0]:
            if self.shot_ok:
                Path(argv[argv.index("-o") + 1]).write_bytes(b"png")
            return SimpleNamespace(returncode=0 if self.shot_ok else 1, stdout="", stderr="")
        return SimpleNamespace(returncode=0, stdout=self.ocr, stderr="")


def guide(ocr, shot_ok=True, tess=True, tmp=None):
    run = FakeRun(ocr, shot_ok)
    return ScreenGuide(run=run, which=lambda n: f"/usr/bin/{n}" if (tess or n != "tesseract") else None, tmp=tmp), run


def test_where_is_answers_with_a_position_and_deletes_the_screenshot(tmp_path):
    g, run = guide(tsv([("Save", 100, 50, 60, 20, 95)]), tmp=tmp_path)
    r = g.where_is("the save button")
    assert r.ok and r.say == "I can see Save at the top left of the screen"
    assert list(tmp_path.iterdir()) == []                                  # nothing is kept
    assert run.calls[1][0].endswith("tesseract") and "tsv" in run.calls[1]


def test_where_is_when_it_cannot_be_found(tmp_path):
    g, _ = guide(tsv([("File", 10, 10, 40, 20, 90)]), tmp=tmp_path)
    r = g.where_is("export")
    assert not r.ok and "couldn't see" in r.say


def test_read_screen_speaks_the_visible_text_in_reading_order(tmp_path):
    g, _ = guide(tsv([("World", 200, 100, 60, 20, 90), ("Hello", 100, 100, 60, 20, 90), ("Next", 100, 300, 60, 20, 90), ("line", 170, 300, 50, 20, 90)]), tmp=tmp_path)
    r = g.read_screen()
    assert r.ok and r.say == "On your screen: Hello World. Next line"


def test_explains_what_is_missing(tmp_path):
    assert "tesseract" in guide("", tess=False, tmp=tmp_path)[0].where_is("save").say.lower()
    assert "screenshot" in guide("", shot_ok=False, tmp=tmp_path)[0].where_is("save").say.lower()


def test_phrases_and_actions():
    assert parse("where is the save button").name == "where_is" and parse("where is the save button").args["target"] == "save"
    assert parse("where's the settings menu").args["target"] == "settings"
    assert parse("what's on my screen").name == "read_screen" and parse("read my screen").name == "read_screen"
    assert parse("where is my ip address").name != "where_is"
    a = Actions(AppIndex([]))
    assert not a.where_is("save").ok and "inside the NOVA app" in a.where_is("save").say
    a = Actions(AppIndex([]), screen=SimpleNamespace(where_is=lambda t: SimpleNamespace(ok=True, say=f"at {t}"), read_screen=lambda: SimpleNamespace(ok=True, say="text")))
    assert a.where_is("save").say == "at save" and a.read_screen().say == "text"


def test_locate_gives_the_centre_in_pixels_and_the_screenshot_size(tmp_path):
    g, _ = guide(tsv([("Save", 100, 50, 60, 20, 95)], w=1920, h=1080), tmp=tmp_path)
    hit, err = g.locate("the save button")
    assert err == "" and (hit.cx, hit.cy, hit.width, hit.height) == (130, 60, 1920, 1080) and hit.label == "Save"


def test_locate_says_why_it_found_nothing(tmp_path):
    hit, err = guide(tsv([("File", 10, 10, 40, 20, 90)]), tmp=tmp_path)[0].locate("export")
    assert hit is None and "couldn't see export" in err
    assert guide("", tess=False, tmp=tmp_path)[0].locate("save")[0] is None


def test_where_is_marks_the_control_with_its_box_as_fractions_of_the_screen(tmp_path):
    marks = []
    g, _ = guide(tsv([("Save", 960, 540, 96, 54, 95)], w=1920, h=1080), tmp=tmp_path)
    g._mark = marks.append
    assert g.where_is("save").ok
    m = marks[0]
    assert (m.fx, m.fy, m.fw, m.fh) == (0.5, 0.5, 0.05, 0.05)


def test_a_failing_marker_never_breaks_the_spoken_answer(tmp_path):
    g, _ = guide(tsv([("Save", 100, 50, 60, 20, 95)]), tmp=tmp_path)

    def boom(_):
        raise RuntimeError("no display")
    g._mark = boom
    assert g.where_is("save").ok


def test_strict_matching_refuses_near_misses_that_the_normal_level_accepts(tmp_path):
    shot = tsv([("Send", 100, 50, 60, 20, 95)])
    assert guide(shot, tmp=tmp_path)[0].locate("end")[0] is not None                  # fine for "where is": it only talks
    assert guide(shot, tmp=tmp_path)[0].locate("end", strict=True)[0] is None          # not fine for a click
    assert guide(shot, tmp=tmp_path)[0].locate("send", strict=True)[0] is not None
