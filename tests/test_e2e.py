"""Real built UI + real dispatcher, driven by clicks, in an offscreen browser (no windows). Needs `pnpm build` output."""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
pytestmark = pytest.mark.skipif(os.environ.get("NOVA_SKIP_E2E") == "1" or not (ROOT / "web" / "out" / "index.html").is_file(),
                                reason="e2e skipped (NOVA_SKIP_E2E=1 or UI not built)")


def run(scenario):
    env = {**os.environ, "QTWEBENGINE_CHROMIUM_FLAGS": "--use-gl=angle --use-angle=swiftshader-webgl --ignore-gpu-blocklist --enable-unsafe-swiftshader"}
    r = subprocess.run([sys.executable, str(Path(__file__).parent / "e2e_check.py"), scenario], capture_output=True, text=True,
                       timeout=300, env=env)
    lines = [ln for ln in r.stdout.splitlines() if ln.startswith("{")]
    if not lines:
        pytest.skip(f"offscreen WebEngine unavailable: {r.stderr[-300:]}")
    return json.loads(lines[-1])


def test_see_models_works_with_the_current_engine():
    r = run("normal")
    assert r["reached"][-1] == "see-models", r
    assert r["picker_ok"] and r["lists_names"] and not r["crashed_generic"] and not r["banner"] and r["errs"] == [], r


def test_old_engine_behind_a_new_page_shows_a_clear_banner_and_does_not_crash():
    """This is the exact crash from the user's screenshot (TypeError reading 'some')."""
    r = run("old-engine")
    assert r["banner"] and r["has_restart_button"], r                 # tells them to restart instead of failing mysteriously
    assert not r["crashed_generic"] and r["lists_names"] and r["errs"] == [], r   # and the model list still works


def test_a_page_that_crashes_while_drawing_shows_a_readable_error_and_keeps_the_app_usable():
    r = run("bad-data")
    assert r["readable_error"] and r["has_restart_button"] and r["sidebar_still_there"] and not r["crashed_generic"], r


def test_ui_and_engine_versions_are_kept_in_sync():
    from core.api import API_VERSION, build_dispatcher
    from core.db import Database

    class Sec:
        backend_name = "fake"
        get = lambda s, n: None; has = lambda s, n: False; set = lambda *a: None; delete = lambda *a: None
    ts = (ROOT / "web" / "lib" / "version.ts").read_text()
    import re
    assert int(re.search(r"UI_API\s*=\s*(\d+)", ts).group(1)) == API_VERSION
    api = build_dispatcher(Database(":memory:"), secrets=Sec())
    assert api.call("app.ping", {})["data"] == {"pong": True, "api": API_VERSION}


def test_restart_is_wired_and_safe():
    from core.api import build_dispatcher
    from core.db import Database

    class Sec:
        backend_name = "fake"
        get = lambda s, n: None; has = lambda s, n: False; set = lambda *a: None; delete = lambda *a: None
    called = []
    assert build_dispatcher(Database(":memory:"), secrets=Sec(), restart=lambda: called.append(1)).call("app.restart", {})["ok"] and called == [1]
    r = build_dispatcher(Database(":memory:"), secrets=Sec()).call("app.restart", {})
    assert r["ok"] is False and "tray" in r["error"]


def test_every_page_opens_without_crashing_and_the_new_screens_work():
    r = run("tour")
    expected = ["loaded", "Home", "Notes", "Projects", "Docker", "Workflows", "Meeting", "Music", "Storage", "Mail", "Workspace", "Assistant", "Settings",
                "docker-again", "docker-logs", "logs-closed", "docker-details", "wf", "wf-editor", "wf-add-step",
                "notes-again", "note-open", "note-rendered", "style-panel", "style-serif", "style-applied", "toolbar-click", "toolbar-formats",
                "projects-again", "project-form", "picker-open", "picker-chosen", "folder-filled",
                "settings-appearance", "appearance-tab", "background-uploaded", "background-applied"]
    assert r["reached"] == expected, f"stopped after {r['reached'][-1:]}: {r}"
    assert not r["page_text_has_crash"] and r["errs"] == [], r


def test_first_run_asks_for_a_name_and_greets_by_it():
    r = run("welcome")
    assert r["reached"] == ["welcome-shown", "backdrop-checked", "name-typed", "home-greets-by-name"], r
    assert r["gl"] == "ok", r        # the water panel (NOVA star) compiles and draws
    assert r["errs"] == [], r


def test_locked_nova_shows_nothing_until_unlocked_and_can_lock_again():
    r = run("locked")
    assert r["reached"] == ["lock-shown", "password-typed", "unlocked", "locked-again"], r
    assert r["errs"] == [], r
