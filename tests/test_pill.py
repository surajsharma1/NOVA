import json
import subprocess
import sys
from pathlib import Path

import pytest

EXPECTED_TRUE = (
    "hidden_when_idle", "visible_in_meeting", "buttons_visible", "flags",
    "stop_first_click_only_arms", "stop_disarms_itself", "stop_second_click_stops",
    "notes_panel_shows_notes_newest_first", "notes_are_escaped", "panel_width_capped",
    "panels_exclusive", "ai_context_line", "ai_send_called", "ai_answer_shown", "ai_error_shown", "no_what_was_asked_button", "ai_panel_resizable", "compact_again_after_close",
    "ai_size_remembered", "font_size_applied", "font_size_limited", "auto_shown_on", "auto_toggle_saved", "backend_answer_followed",
    "listen_starts", "listen_failure_unchecks", "panels_close_when_meeting_ends", "pause_works", "resume_works",
    "note_open", "closed_when_meeting_stops", "standalone_stays", "standalone_saved_and_hidden", "empty_focus_out_collapses", "typed_text_kept",
    "capture_hides_pill", "capture_hold_survives_refresh", "capture_pill_returns", "shotwatch_sees_tool", "shotwatch_ignores_others")


def test_pill_behaviour_offscreen():
    r = subprocess.run([sys.executable, str(Path(__file__).parent / "pill_check.py")], capture_output=True, text=True, timeout=90)
    if r.returncode != 0 and "could not load the Qt platform plugin" in r.stderr:
        pytest.skip("Qt offscreen platform unavailable")
    assert r.returncode == 0, r.stderr[-1000:]
    res = json.loads(r.stdout.strip().splitlines()[-1])
    w, h = res["compact_size"]
    assert w < 520 and h < 80, f"pill window is oversized: {w}x{h}"            # was ~200x520 before the fix
    assert res["title"] == "NOVA Pill"
    failed = [k for k in EXPECTED_TRUE if res.get(k) is not True]
    assert not failed, f"failed: {failed}\n{res}"
