import base64

import pytest

from core.backgrounds import Backgrounds
from core.bridge import ApiError
from core.db import Database
from core.settings import Settings

PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 64
JPG = b"\xff\xd8\xff\xe0" + b"1" * 64
WEBP = b"RIFF\x00\x00\x00\x00WEBP" + b"2" * 32
b64 = lambda b: base64.b64encode(b).decode()


@pytest.fixture
def bg(tmp_path):
    return Backgrounds(Settings(Database(":memory:")), tmp_path / "bg")


def test_add_list_get_select_delete(bg, tmp_path):
    a = bg.add("Sunset", b64(PNG), b64(JPG))["id"]
    b = bg.add("  City   lights ", b64(WEBP), b64(JPG))["id"]
    rows = bg.list()
    assert [r["name"] for r in rows] == ["Sunset", "City lights"] and rows[1]["current"] and rows[0]["thumb"].startswith("data:image/jpeg")
    assert bg.get(a)["dataUrl"] == "data:image/png;base64," + b64(PNG)
    assert bg.current()["id"] == b                                  # the newest upload becomes the background
    bg.select(a)
    assert bg.current()["dataUrl"].startswith("data:image/png")
    bg.select(None)
    assert bg.current()["dataUrl"] == ""
    bg.delete(a)
    assert [r["id"] for r in bg.list()] == [b]
    assert not list((tmp_path / "bg").glob(f"{a}*"))               # both files are gone from disk


def test_files_are_private(bg, tmp_path):
    i = bg.add("x", b64(PNG), b64(JPG))["id"]
    assert (tmp_path / "bg").stat().st_mode & 0o777 == 0o700
    assert (tmp_path / "bg" / f"{i}.png").stat().st_mode & 0o777 == 0o600


@pytest.mark.parametrize("data,thumb", [(b64(b"GIF89a....."), b64(JPG)), (b64(b"<svg onload=alert(1)>"), b64(JPG)),
                                         (b64(PNG), b64(PNG)), ("!!notbase64!!", b64(JPG)), (None, b64(JPG)), ("", b64(JPG))])
def test_rejects_anything_that_is_not_a_real_picture(bg, data, thumb):
    with pytest.raises(ApiError):
        bg.add("x", data, thumb)
    assert bg.list() == []


def test_size_and_count_limits(bg):
    with pytest.raises(ApiError, match="too large"):
        bg.add("x", b64(PNG + b"0" * 6_000_000), b64(JPG))
    for n in range(24):
        bg.add(str(n), b64(PNG), b64(JPG))
    with pytest.raises(ApiError, match="up to 24"):
        bg.add("one more", b64(PNG), b64(JPG))


def test_missing_file_clears_the_selection(bg, tmp_path):
    i = bg.add("x", b64(PNG), b64(JPG))["id"]
    (tmp_path / "bg" / f"{i}.png").unlink()
    assert bg.current()["dataUrl"] == ""


def test_prefs_validated(bg):
    assert bg.prefs() == {"dim": 45, "blur": 0}
    assert bg.prefs({"dim": 60, "blur": 8}) == {"dim": 60, "blur": 8}
    for bad in ({"dim": 95}, {"blur": -1}, {"dim": True}, {"x": 1}):
        with pytest.raises(ApiError):
            bg.prefs(bad)


def test_path_ids_cannot_escape(bg):
    for bad in ("../../etc/passwd", "a/b", ""):
        with pytest.raises(ApiError):
            bg.get(bad)


def test_animated_backgrounds_select_and_validate(bg):
    from core.backgrounds import ANIMATED
    bg.select("anim:ribbon-field")
    cur = bg.current()
    assert cur["animated"] == "ribbon-field" and cur["dataUrl"] == ""
    with pytest.raises(ApiError):
        bg.select("anim:../../etc")
    with pytest.raises(ApiError):
        bg.select("anim:nope")
    bg.select(None)
    assert bg.current()["animated"] == ""
    assert len(ANIMATED) == len(set(ANIMATED))


def test_registry_in_the_web_ui_matches_the_allow_list():
    import re
    from pathlib import Path
    from core.backgrounds import ANIMATED
    ts = (Path(__file__).resolve().parent.parent / "web/components/threeui/bg/registry.tsx").read_text()
    assert re.findall(r'\{ id: "([a-z-]+)"', ts) == list(ANIMATED)
