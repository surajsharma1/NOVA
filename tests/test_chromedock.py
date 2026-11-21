import json
import re
from types import SimpleNamespace

import pytest

from core.chromedock import ChromeDock, SCRIPT


class Rec:
    def __init__(self): self.calls = []
    def __call__(self, argv, **kw):
        self.calls.append(argv)
        out = "i 7\n" if "loadScript" in argv else ""
        return SimpleNamespace(returncode=0, stdout=out)


def dock(tmp_path, chrome="/usr/bin/google-chrome-stable"):
    rec, launched = Rec(), []
    d = ChromeDock(run=rec, popen=lambda argv, **k: launched.append(argv), which=lambda n: f"/usr/bin/{n}" if n in ("busctl", "google-chrome-stable") and chrome else None, pid=4242, path=tmp_path / "d.js")
    return d, rec, launched


def test_show_starts_chrome_once_in_app_mode_and_loads_a_script_with_the_numbers(tmp_path):
    d, rec, launched = dock(tmp_path)
    assert d.show("gmail", "https://mail.google.com/", 10, 20, 800, 600) and d.show("gmail", "https://mail.google.com/", 10, 20, 900, 600)
    assert launched == [["/usr/bin/google-chrome-stable", "--app=https://mail.google.com/"]]          # launched once, not per move
    src = (tmp_path / "d.js").read_text()
    params = json.loads(re.search(r"var P = (\{.*?\});", src).group(1))
    assert params == {"pid": 4242, "host": "mail.google.com", "x": 10, "y": 20, "w": 900, "h": 600}
    assert any("run" in c for c in rec.calls)


def test_only_a_plain_https_host_can_reach_the_script(tmp_path):
    d, _, launched = dock(tmp_path)
    for bad in ("http://mail.google.com/", 'https://x"; evil();//.com/', "javascript:alert(1)", "https:///nohost"):
        with pytest.raises(ValueError):
            d.show("x", bad, 0, 0, 100, 100)
    assert launched == []


def test_hide_and_close_use_one_shot_scripts_and_close_allows_a_relaunch(tmp_path):
    d, rec, launched = dock(tmp_path)
    d.show("gmail", "https://mail.google.com/", 0, 0, 100, 100)
    d.close("gmail", "https://mail.google.com/")
    assert "closeWindow()" in (tmp_path / "d.js").read_text() and '"mail.google.com"' in (tmp_path / "d.js").read_text()
    d.show("gmail", "https://mail.google.com/", 0, 0, 100, 100)
    assert len(launched) == 2


def test_without_chrome_nothing_happens_and_the_dock_is_unavailable(tmp_path):
    d, rec, launched = dock(tmp_path, chrome=None)
    assert not d.available() and not d.show("gmail", "https://mail.google.com/", 0, 0, 100, 100) and launched == []


def test_script_text_has_no_unfilled_placeholders():
    assert "%(" not in SCRIPT.replace("%(params)s", "")
