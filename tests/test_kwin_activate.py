import os
import subprocess
from types import SimpleNamespace

from core import kwin


class FakeBus:
    """Stands in for `busctl --user call org.kde.KWin ...`; records the calls."""

    def __init__(self, load_reply="i 7\n", fail=False):
        self.calls, self.load_reply, self.fail = [], load_reply, fail

    def __call__(self, argv, **kw):
        if self.fail:
            raise OSError("no busctl")
        self.calls.append(argv[4:])
        out = self.load_reply if "loadScript" in argv else ""
        return SimpleNamespace(returncode=0, stdout=out)


def test_activate_script_is_constant_and_skips_the_pill_and_non_windows():
    s = kwin.ACTIVATE_SCRIPT
    assert "workspace.activeWindow = w" in s and "isPill(w)" in s and "normalWindow" in s
    assert "windowAdded.connect" in s and "frameGeometry.width <= 1" in s     # waits for a window that is not mapped yet
    assert "if (w.active) done[" in s and "catch (e) { return; }" in s        # done only once really active; failures are retried
    assert kwin.PILL_TITLE in s and "{" in s and "%(" not in s   # the pill title was substituted, nothing is left to inject


def test_activate_runs_the_script_in_kwin_then_removes_it(tmp_path):
    bus, path = FakeBus(), tmp_path / "nova-activate.js"
    seen = {}
    def run(argv, **kw):
        if "loadScript" in argv:
            seen["body"] = path.read_text(); seen["mode"] = os.stat(path).st_mode & 0o777
        return bus(argv, **kw)
    assert kwin.activate_main_window(run=run, path=path, sleep=lambda s: None) is True
    names = [c[2] for c in bus.calls]
    assert names == ["unloadScript", "loadScript", "run", "unloadScript"]            # stale copy removed, loaded, run, cleaned up
    assert bus.calls[1][-1] == kwin.ACTIVATE_PLUGIN and bus.calls[2][0] == "/Scripting/Script7"
    assert seen["body"] == kwin.ACTIVATE_SCRIPT and seen["mode"] == 0o600
    assert not path.exists()


def test_activate_keeps_watching_for_a_few_seconds_so_a_late_window_is_caught(tmp_path):
    waited = []
    kwin.activate_main_window(run=FakeBus(), path=tmp_path / "a.js", sleep=waited.append)
    assert waited == [kwin.ACTIVATE_WATCH_S] and kwin.ACTIVATE_WATCH_S >= 2


def test_activate_without_kwin_fails_quietly(tmp_path):
    path = tmp_path / "a.js"
    assert kwin.activate_main_window(run=FakeBus(fail=True), path=path, sleep=lambda s: None) is False
    assert not path.exists()


def test_activate_refused_load_still_cleans_up(tmp_path):
    bus, path = FakeBus(load_reply="i -1\n"), tmp_path / "a.js"
    assert kwin.activate_main_window(run=bus, path=path, sleep=lambda s: None) is False
    assert [c[2] for c in bus.calls][-1] == "unloadScript" and not path.exists()


def test_activate_survives_a_hung_bus(tmp_path):
    def hang(argv, **kw):
        raise subprocess.TimeoutExpired(argv, 5)
    assert kwin.activate_main_window(run=hang, path=tmp_path / "a.js", sleep=lambda s: None) is False


def test_unwritable_script_location_is_a_clean_false(tmp_path):
    blocker = tmp_path / "file"; blocker.write_text("x")
    assert kwin.activate_main_window(run=FakeBus(), path=blocker / "sub" / "a.js", sleep=lambda s: None) is False


# ---- the assistant window pin ----
def test_pin_script_places_the_assistant_on_the_right_above_everything_on_every_desktop():
    s = kwin.PIN_SCRIPT
    assert kwin.ASSISTANT_TITLE == "NOVA Assistant" and kwin.ASSISTANT_TITLE in s and "%(" not in s
    assert "a.x + a.width - g.width" in s                                              # right edge of the screen it is on
    assert "keepAbove = true" in s and "onAllDesktops = true" in s and "skipTaskbar = true" in s
    assert "interactiveMoveResizeFinished" in s                                        # a window the user dragged stays where they put it
    assert "isAssistant(w)" in s


def test_assistant_window_is_not_the_meeting_pill_nor_a_target_of_the_activation_script():
    assert kwin.ASSISTANT_TITLE != kwin.PILL_TITLE
    assert "isAssistant(w) || !w.normalWindow" in kwin.ACTIVATE_SCRIPT                   # never stolen focus for
    assert "!isPill(w) && !isAssistant(w)" in kwin.RELEASE_SCRIPT                        # handed back to normal when stealth is switched off


def test_pin_loads_runs_and_unloads(tmp_path):
    bus, path = FakeBus(), tmp_path / "pin.js"
    pin = kwin.AssistantPin(run=bus, path=path)
    assert pin.enable() is True and pin.enable() is True                                # idempotent: loaded once
    assert [c[2] for c in bus.calls] == ["unloadScript", "loadScript", "run"]
    assert bus.calls[1][-1] == f"{kwin.PIN_PLUGIN}-{os.getpid()}" and path.read_text() == kwin.PIN_SCRIPT
    pin.disable()
    assert [c[2] for c in bus.calls][-1] == "unloadScript" and not path.exists() and pin.loaded is False


def test_pin_failures_are_not_fatal(tmp_path):
    assert kwin.AssistantPin(run=FakeBus(fail=True), path=tmp_path / "p.js").enable() is False
    assert kwin.AssistantPin(run=FakeBus(load_reply="i -1\n"), path=tmp_path / "p2.js").enable() is False
    kwin.AssistantPin(run=FakeBus(fail=True), path=tmp_path / "p3.js").disable()        # must not raise


def test_two_processes_never_replace_each_others_pin_script(tmp_path):
    a_bus, b_bus = FakeBus(), FakeBus()
    a = kwin.AssistantPin(run=a_bus, path=tmp_path / "a.js", pid=111)
    b = kwin.AssistantPin(run=b_bus, path=tmp_path / "b.js", pid=222)
    a.enable(); b.enable()
    assert a_bus.calls[1][-1] == "nova-assistant-pin-111" and b_bus.calls[1][-1] == "nova-assistant-pin-222"
    b.disable()
    assert b_bus.calls[-1][-1] == "nova-assistant-pin-222" and a.loaded is True            # B leaving leaves A's script alone
