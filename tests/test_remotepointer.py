from types import SimpleNamespace

import pytest

from core import remotekeys
from core.remotekeys import BTN_LEFT, PortalKeyboard, pointer_steps


def test_pointer_steps_add_up_exactly_and_stay_small():
    for dx, dy in [(0, 0), (1, 1), (250, 0), (-2100, -1180), (333, 777), (-5, 400)]:
        steps = pointer_steps(dx, dy)
        assert round(sum(s[0] for s in steps), 6) == dx and round(sum(s[1] for s in steps), 6) == dy
        assert all(abs(sx) <= remotekeys.STEP_PX and abs(sy) <= remotekeys.STEP_PX for sx, sy in steps)


class FakeConn:
    def __init__(self):
        self.calls = []

    def send_and_get_reply(self, msg):
        self.calls.append((msg.header.fields[3], msg.body))     # (member, body)


def calls_of(fn, *args, **kw):
    conn = FakeConn()
    fn(conn, "/session", *args, **kw)
    return conn.calls


def simulate(calls, start, width, height):
    """Where the pointer ends up if the compositor clamps it to the screen after every relative move."""
    x, y = start
    for member, body in calls:
        if member == "NotifyPointerMotion":
            x, y = min(max(0, x + body[2]), width - 1), min(max(0, y + body[3]), height - 1)
    return x, y


@pytest.mark.parametrize("start", [(0, 0), (1919, 1079), (960, 540), (17, 1000), (1500, 3)])
@pytest.mark.parametrize("target", [(400, 300), (0, 0), (1919, 1079), (960, 540)])
def test_move_to_lands_on_the_target_from_anywhere_on_the_screen(start, target):
    calls = calls_of(PortalKeyboard()._move_to, target[0], target[1], 1920, 1080, pause=lambda s: None)
    x, y = simulate(calls, start, 1920, 1080)
    assert (round(x, 3), round(y, 3)) == target


def test_click_presses_and_releases_the_left_button():
    calls = calls_of(PortalKeyboard()._click, BTN_LEFT, pause=lambda s: None)
    assert [(m, b[2], b[3]) for m, b in calls] == [("NotifyPointerButton", BTN_LEFT, 1), ("NotifyPointerButton", BTN_LEFT, 0)]


def test_click_at_rejects_points_outside_the_screen():
    with pytest.raises(ValueError):
        PortalKeyboard().click_at(5000, 10, 1920, 1080)
    with pytest.raises(ValueError):
        PortalKeyboard().click_at(-1, 10, 1920, 1080)
