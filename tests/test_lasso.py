import json
import subprocess
import sys
from pathlib import Path

import pytest

from assistant.lasso import ring_rect
from assistant.screen import Mark


def test_ring_rect_surrounds_the_control_with_a_margin():
    x, y, w, h = ring_rect(Mark(0.5, 0.5, 0.05, 0.05), 1920, 1080)
    assert x < 960 and y < 540 and x + w > 960 + 96 and y + h > 540 + 54


def test_ring_rect_has_a_minimum_size_so_a_tiny_icon_is_still_easy_to_see():
    _, _, w, h = ring_rect(Mark(0.5, 0.5, 0.001, 0.001), 1920, 1080)
    assert w >= 56 and h >= 56


def test_ring_rect_stays_on_the_screen_at_the_edges():
    for m in (Mark(0, 0, 0.02, 0.02), Mark(0.99, 0.99, 0.02, 0.02)):
        x, y, w, h = ring_rect(m, 1920, 1080)
        assert x >= 0 and y >= 0 and x + w <= 1920 and y + h <= 1080


def test_ring_rect_ignores_nonsense():
    assert ring_rect(Mark(float("nan"), 0, 0.1, 0.1), 1920, 1080) is None
    assert ring_rect(Mark(0.5, 0.5, 0, 0), 1920, 1080) is not None
    assert ring_rect(Mark(0.5, 0.5, 0.1, 0.1), 0, 0) is None


def test_the_overlay_behaves_offscreen():
    r = subprocess.run([sys.executable, str(Path(__file__).parent / "lasso_check.py")], capture_output=True, text=True, timeout=60)
    if r.returncode != 0 and "could not load the Qt platform plugin" in r.stderr:
        pytest.skip("Qt offscreen platform unavailable")
    assert r.returncode == 0, r.stderr[-1000:]
    res = json.loads(r.stdout.strip().splitlines()[-1])
    failed = {k: v for k, v in res.items() if v is not True}
    assert not failed, failed
