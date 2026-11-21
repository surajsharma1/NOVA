import json
import subprocess
import sys
from pathlib import Path

import pytest


def test_overlay_behaviour_offscreen():
    r = subprocess.run([sys.executable, str(Path(__file__).parent / "assistant_overlay_check.py")], capture_output=True, text=True, timeout=60)
    if r.returncode != 0 and "could not load the Qt platform plugin" in r.stderr:
        pytest.skip("Qt offscreen platform unavailable")
    assert r.returncode == 0, r.stderr[-1000:]
    res = json.loads(r.stdout.strip().splitlines()[-1])
    failed = [k for k, v in res.items() if v is not True]
    assert not failed, f"failed: {failed}\n{res}"


def test_duckduckgo_pages_use_the_dark_theme_and_other_sites_are_untouched():
    from assistant.panel import themed
    assert themed("https://duckduckgo.com/?q=a+b&ia=web") == "https://duckduckgo.com/?q=a+b&ia=web&kae=d"
    assert themed("https://duckduckgo.com/?q=a&kae=-1") == "https://duckduckgo.com/?q=a&kae=-1"
    assert themed("https://example.org/?q=a") == "https://example.org/?q=a"
