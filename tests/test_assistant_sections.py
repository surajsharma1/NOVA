"""NOVA's own sections as assistant tools: each tool through the Toolbox, with a fake engine (tests/sections_fakes.py)."""
from types import SimpleNamespace

import pytest

from assistant.sections import ASK_FIRST, SECTION_NAMES, SECTION_TOOLS
from assistant.sections.base import LOCKED_SAY, NOT_HERE
from assistant.tools import TOOLS, Toolbox
from sections_fakes import FakeApi, base_data, sections


def toolbox(api=None, **kw):
    api = api or FakeApi(base_data())
    return Toolbox(SimpleNamespace(), sections=sections(api, **kw)), api


def call(tool, **args):
    box, api = toolbox()
    return box.call(tool, args), api


# ===================== catalogue =====================
def test_every_section_tool_is_in_the_catalogue_with_a_doc_and_valid_risk():
    names = {t.name for t in TOOLS}
    assert SECTION_NAMES <= names and len(SECTION_TOOLS) == len(SECTION_NAMES)
    assert all(t.risk in ("read", "act", "confirm") and len(t.doc) > 15 for t in SECTION_TOOLS)
    assert len(names) == len(TOOLS)                                   # no clash with an existing tool


def test_the_risky_tools_always_ask_first():
    assert ASK_FIRST >= {"delete_note", "container_action", "prune_docker", "run_workflow", "stop_workflow", "stop_meeting", "create_event", "delete_event", "delete_task"}
    assert not ASK_FIRST & {"list_notes", "create_note", "start_project", "set_setting", "complete_task", "open_section", "music_command"}


def test_the_agent_catalogue_lists_them_and_marks_the_confirmed_ones():
    text = toolbox()[0].catalogue()
    assert "- delete_note(title): " in text and "[the user must confirm]" in [l for l in text.splitlines() if l.startswith("- delete_note")][0]
    assert "[the user must confirm]" not in [l for l in text.splitlines() if l.startswith("- list_notes")][0]


def test_arguments_are_validated_before_anything_runs():
    box, api = toolbox()
    assert not box.call("read_note", {}).ok and not box.call("read_note", {"title": "  "}).ok
    assert not box.call("read_note", {"title": "x" * 400}).ok and not box.call("read_note", {"title": "a\0b"}).ok
    assert not box.call("pin_note", {"title": "x", "pinned": "maybe"}).ok and not box.call("music_command", {"action": "volume", "value": "loud"}).ok
    assert api.calls == []


def test_without_the_nova_app_the_tools_say_so():
    box = Toolbox(SimpleNamespace(), sections=None)
    r = box.call("list_notes", {})
    assert not r.ok and r.text == NOT_HERE and box.preflight("delete_note", {"title": "x"}).text == NOT_HERE and not box.asks_first("delete_note", {"title": "x"})


# ===================== locked =====================
@pytest.mark.parametrize("name,args", [("list_notes", {}), ("delete_note", {"title": "Trip"}), ("start_project", {"name": "nova"}), ("container_action", {"action": "stop", "name": "web"}),
                                       ("run_workflow", {"name": "deploy"}), ("start_meeting", {}), ("now_playing", {}), ("set_setting", {"name": "theme", "value": "dark"}),
                                       ("complete_task", {"title": "call mom"}), ("open_section", {"name": "notes"}), ("find_contact", {"name": "tarun"}), ("storage_cleanups", {})])
def test_every_section_tool_refuses_while_nova_is_locked(name, args):
    api = FakeApi(base_data(), locked="NOVA is locked.")
    box, _ = toolbox(api)
    r = box.call(name, args)
    assert not r.ok and r.text == LOCKED_SAY and api.calls == []
    assert box.preflight(name, args) is None or box.preflight(name, args).text == LOCKED_SAY


def test_a_lock_that_closes_between_the_check_and_the_call_is_refused_too():
    api = FakeApi({"notes.list": lambda p: {"ok": False}})
    api.call = lambda m, p, external=False: {"ok": False, "error": "x", "locked": True}
    assert toolbox(api)[0].call("list_notes", {}).text == LOCKED_SAY


def test_an_engine_that_blows_up_never_raises():
    api = FakeApi({"notes.list": lambda p: 1 / 0})
    api.call = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom"))
    r = toolbox(api)[0].call("list_notes", {})
    assert not r.ok and "didn't work" in r.text


# ===================== notes =====================
def test_list_notes_counts_first_then_names_the_latest():
    r, api = call("list_notes")
    assert r.spoken.startswith("You have 4 notes. The latest are Shopping, Budget 2026 and Budget ideas.") and "milk eggs" in r.text
    assert api.payloads("notes.list") == [{"query": "", "limit": 0}]


def test_list_notes_with_a_query_and_with_nothing():
    r, _ = call("list_notes", query="rent")
    assert r.spoken.startswith("You have 1 note about rent. The latest is Budget 2026.")
    assert call("list_notes", query="zzz")[0].text == "You have no notes about zzz."


def test_read_note_speaks_a_snippet_and_returns_the_text():
    r, _ = call("read_note", title="shopping")
    assert r.ok and r.spoken == "Shopping says: milk eggs." and "milk\neggs" in r.text.replace(" ", "\n") or "milk eggs" in r.text
    assert call("read_note", title="trip")[0].text == "Trip is empty."


def test_read_note_asks_which_one_when_two_match_and_says_when_none_does():
    r, _ = call("read_note", title="budget")
    assert not r.ok and r.text.startswith("Which note did you mean") and "Budget 2026" in r.text and "Budget ideas" in r.text
    assert "couldn't find a note called quantum" in call("read_note", title="quantum")[0].text


def test_read_note_tolerates_a_misspelling():
    assert call("read_note", title="shoping")[0].ok


def test_create_note_passes_title_and_body():
    r, api = call("create_note", title="  Groceries ", content="milk and eggs")
    assert r.ok and api.payloads("notes.create") == [{"title": "Groceries", "body": "milk and eggs"}] and r.spoken == "Created the note Groceries."


def test_create_note_refuses_an_enormous_body():
    r, api = call("create_note", title="x", content="y" * 25_000)
    assert not r.ok and "notes.create" not in api.methods()


def test_append_to_note_adds_a_new_line_and_keeps_the_title():
    r, api = call("append_to_note", title="shopping", content="bread")
    assert r.ok and api.payloads("notes.update") == [{"id": 1, "title": "Shopping", "body": "milk\neggs\nbread"}]


def test_append_to_an_empty_note_and_with_nothing_to_add():
    _, api = call("append_to_note", title="trip", content="book flights")
    assert api.payloads("notes.update")[0]["body"] == "book flights"
    r, api = call("append_to_note", title="trip", content="   ")
    assert not r.ok and not api.payloads("notes.update")


def test_append_to_an_ambiguous_note_changes_nothing():
    r, api = call("append_to_note", title="budget", content="x")
    assert not r.ok and "notes.update" not in api.methods()


def test_pin_and_unpin():
    r, api = call("pin_note", title="trip")
    assert r.spoken == "Pinned Trip." and api.payloads("notes.setPinned") == [{"id": 4, "pinned": True}]
    r, api = call("pin_note", title="shopping", pinned=False)
    assert r.spoken == "Unpinned Shopping." and api.payloads("notes.setPinned") == [{"id": 1, "pinned": False}]


def test_delete_note_is_asked_first_with_the_real_title_and_only_then_done():
    box, api = toolbox()
    args = box.prepare("delete_note", {"title": "trip"})
    assert box.asks_first("delete_note", args) and box.preflight("delete_note", args) is None
    assert box.describe("delete_note", args) == "Delete the note Trip? This can't be undone."
    assert "notes.delete" not in api.methods()
    assert box.call("delete_note", args).spoken == "Deleted Trip." and api.payloads("notes.delete") == [{"id": 4}]


def test_delete_note_that_is_ambiguous_or_missing_never_reaches_the_yes():
    box, api = toolbox()
    assert box.preflight("delete_note", {"title": "budget"}).text.startswith("Which note")
    assert "couldn't find" in box.preflight("delete_note", {"title": "quantum"}).text
    assert not box.call("delete_note", {"title": "budget"}).ok and "notes.delete" not in api.methods()


# ===================== projects =====================
def test_list_projects_counts_first():
    r, _ = call("list_projects")
    assert r.spoken == "You have 2 projects: NOVA and Portfolio site." and "/home/u/nova" in r.text


def test_start_project_matches_a_part_of_the_name_and_reports_failures():
    r, api = call("start_project", name="portfolio")
    assert r.ok and r.spoken == "Started Portfolio site." and api.payloads("projects.start") == [{"id": 2}]
    data = base_data()
    data["projects.start"] = {"ok": False, "steps": [{"what": "editor", "ok": False, "error": "code isn't installed"}], "warnings": []}
    r = toolbox(FakeApi(data))[0].call("start_project", {"name": "nova"})
    assert not r.ok and "code isn't installed" in r.spoken


def test_start_project_warnings_are_added_and_missing_projects_are_named():
    data = base_data()
    data["projects.start"] = {"ok": True, "steps": [{"what": "editor", "ok": True}], "warnings": ["Port 3000 is already in use"]}
    assert "Port 3000" in toolbox(FakeApi(data))[0].call("start_project", {"name": "nova"}).text
    assert "couldn't find a project called ghost" in call("start_project", name="ghost")[0].text


def test_pin_project_and_empty_list():
    r, api = call("pin_project", name="nova", pinned=False)
    assert r.spoken == "Unpinned NOVA." and api.payloads("projects.setPinned") == [{"id": 1, "pinned": False}]
    data = {**base_data(), "projects.list": []}
    assert toolbox(FakeApi(data))[0].call("list_projects", {}).text == "You have no projects yet."


# ===================== docker =====================
def test_list_running_containers_and_the_status_when_docker_is_down():
    r, _ = call("list_containers")
    assert r.spoken == "2 containers are running: web and web-db." and "nginx" in r.text
    down = {**base_data(), "docker.ps": {"status": "stopped", "message": "Docker is installed but not running.", "containers": []}}
    r = toolbox(FakeApi(down))[0].call("list_containers", {})
    assert not r.ok and r.text == "Docker is installed but not running."
    assert toolbox(FakeApi({**base_data(), "docker.ps": {"status": "ok", "message": "", "containers": []}}))[0].call("list_containers", {}).text == "No containers are running."


def test_list_all_containers_counts_running_and_stopped():
    r, api = call("list_containers", show_all=True)
    assert r.spoken == "2 running and 1 stopped." and "cache (exited" in r.text and "docker.overview" in api.methods()


def test_container_logs_speak_the_last_line_and_clamp_the_size():
    r, api = call("container_logs", name="aaa" if False else "web-db", lines=9999)
    assert r.ok and r.spoken == "web-db's last line: GET /health 200" and "line one" in r.text
    assert api.payloads("docker.logs") == [{"id": "bbb222", "tail": 200}]
    assert call("container_logs", name="cache", lines=1)[1].payloads("docker.logs")[0]["tail"] == 5


def test_a_container_name_that_matches_two_asks_which():
    data = {**base_data(), "docker.overview": {"status": "ok", "message": "", "containers": [{**ALL, "state": "running"} for ALL in [
        {"id": "a", "name": "web-1", "image": "x", "status": ""}, {"id": "b", "name": "web-2", "image": "x", "status": ""}]]}}
    r = toolbox(FakeApi(data))[0].call("container_logs", {"name": "web"})
    assert not r.ok and "Which container did you mean: web-1 and web-2?" == r.text


def test_empty_logs():
    data = {**base_data(), "docker.logs": {"text": "  \n", "truncated": False}}
    assert toolbox(FakeApi(data))[0].call("container_logs", {"name": "web"}).text == "web has printed nothing yet."


def test_stopping_and_restarting_ask_first_but_starting_does_not():
    box, api = toolbox()
    assert box.asks_first("container_action", {"action": "restart", "name": "web"}) and box.asks_first("container_action", {"action": "stop", "name": "web"})
    assert not box.asks_first("container_action", {"action": "start", "name": "cache"})
    assert box.describe("container_action", {"action": "restart", "name": "cache"}) == "Restart the container cache?"
    assert box.call("container_action", {"action": "start", "name": "cache"}).spoken == "Started cache."
    assert api.payloads("docker.action") == [{"action": "start", "id": "ccc333"}]


def test_container_action_rejects_unknown_actions_and_unknown_containers():
    box, api = toolbox()
    assert not box.call("container_action", {"action": "rm", "name": "web"}).ok and not box.call("container_action", {"action": "kill", "name": "web"}).ok
    assert box.preflight("container_action", {"action": "rm", "name": "web"}).text == "I can start, stop or restart a container."
    assert "couldn't find a container called ghost" in box.preflight("container_action", {"action": "stop", "name": "ghost"}).text
    assert "docker.action" not in api.methods()


def test_restart_runs_after_the_yes_and_prune_is_confirmed():
    box, api = toolbox()
    assert box.call("container_action", {"action": "restart", "name": "web-db"}).spoken == "Restarted web-db."
    assert api.payloads("docker.action") == [{"action": "restart", "id": "bbb222"}]
    assert box.describe("prune_docker", {"what": "images"}) == "Remove unused images?"
    assert box.call("prune_docker", {"what": "images"}).text == "Cleaned up. Freed 1.2 GB."
    assert not box.call("prune_docker", {"what": "volumes"}).ok


# ===================== workflows =====================
def test_list_and_run_workflows():
    box, api = toolbox()
    r = box.call("list_workflows", {})
    assert r.spoken == "You have 2 workflows: Deploy and Morning setup." and "ship it" in r.text
    assert box.asks_first("run_workflow", {"name": "deploy"}) and box.describe("run_workflow", {"name": "dep"}) == "Run the workflow Deploy?"
    assert box.call("run_workflow", {"name": "morning"}).spoken == "Running Morning setup." and api.payloads("workflows.run") == [{"id": 2}]
    assert box.preflight("run_workflow", {"name": "ghost"}).ok is False


def test_workflow_status_and_stopping():
    box, api = toolbox()
    assert box.call("workflow_status", {}).spoken == "Deploy is running." and "step one" in box.call("workflow_status", {}).text
    assert box.preflight("stop_workflow", {}) is None and box.describe("stop_workflow", {}) == "Stop the workflow Deploy?"
    assert box.call("stop_workflow", {}).spoken == "Stopping Deploy." and api.payloads("workflows.stop") == [{"runId": 5}]


def test_nothing_to_stop_or_report():
    idle = {**base_data(), "workflows.status": {"runId": 5, "name": "Deploy", "status": "done", "log": [], "total": 0}}
    box = toolbox(FakeApi(idle))[0]
    assert box.preflight("stop_workflow", {}).text == "No workflow is running." and box.call("stop_workflow", {}).text == "No workflow is running."
    assert box.call("workflow_status", {}).spoken == "Deploy finished."
    none = {**base_data(), "workflows.status": None}
    assert toolbox(FakeApi(none))[0].call("workflow_status", {}).text == "No workflow has run yet."
    assert toolbox(FakeApi({**base_data(), "workflows.list": []}))[0].call("list_workflows", {}).text == "You have no workflows yet."


# ===================== meeting =====================
def test_meeting_lifecycle_sentences():
    box, api = toolbox()
    assert box.call("start_meeting", {"title": "Standup"}).spoken == "Started Standup." and api.payloads("meeting.start") == [{"title": "Standup"}]
    assert box.call("pause_meeting", {}).spoken == "Meeting paused." and box.call("resume_meeting", {}).spoken == "Meeting resumed."
    assert box.asks_first("stop_meeting", {}) and box.describe("stop_meeting", {}) == "Stop the meeting and save its notes?"
    assert box.call("stop_meeting", {}).spoken == "The meeting ended after 12 minutes. Notes saved."


def test_stop_meeting_reports_a_failed_save():
    data = {**base_data(), "meeting.stop": {"sessionId": 3, "duration": 60, "outputError": "disk full"}}
    assert "couldn't save the meeting files" in toolbox(FakeApi(data))[0].call("stop_meeting", {}).text


def test_a_meeting_that_is_already_running_is_reported_plainly():
    data = {**base_data(), "meeting.start": Exception("A meeting is already in progress")}
    r = toolbox(FakeApi(data))[0].call("start_meeting", {})
    assert not r.ok and r.text == "A meeting is already in progress."


def test_add_meeting_note_status_and_summary():
    box, api = toolbox()
    assert box.call("add_meeting_note", {"content": "  budget "}).spoken == "Added to the meeting notes." and api.payloads("meeting.addNote") == [{"text": "budget"}]
    assert box.call("meeting_status", {}).text == "No meeting is running."
    running = {**base_data(), "meeting.state": {"state": "paused", "sessionId": 3, "title": "Standup", "elapsed": 300}}
    assert toolbox(FakeApi(running))[0].call("meeting_status", {}).text == "The meeting Standup is paused, 5 minutes in."
    r = box.call("last_meeting_summary", {})
    assert r.spoken == "Your last meeting, Standup, ran 30 minutes and has 2 notes." and "budget approved" in r.text
    assert toolbox(FakeApi({**base_data(), "meeting.sessions": []}))[0].call("last_meeting_summary", {}).text == "You have no finished meetings yet."


# ===================== music =====================
def test_now_playing_prefers_nova_s_player_then_the_desktop_player():
    data = {**base_data(), "music.local.state": {"online": True, "status": "Playing", "title": "Tum Hi Ho", "artist": "Arijit Singh"}}
    assert toolbox(FakeApi(data))[0].call("now_playing", {}).spoken == "Playing: Tum Hi Ho by Arijit Singh."
    system = {**base_data(), "music.state": {"online": True, "status": "Paused", "title": "Yellow", "artist": ""}}
    r = toolbox(FakeApi(system))[0].call("now_playing", {})
    assert r.spoken == "Paused: Yellow." and "media player" in r.text
    assert call("now_playing")[0].text == "Nothing is playing."


def test_music_commands_go_to_the_player_that_is_playing():
    local = {**base_data(), "music.local.state": {"online": True, "status": "Playing", "title": "A"}}
    box, api = toolbox(FakeApi(local))
    assert box.call("music_command", {"action": "next"}).spoken == "Next track." and api.payloads("music.local.command") == [{"name": "Next", "value": None}]
    assert box.call("music_command", {"action": "volume", "value": 40}).spoken == "Player volume 40 percent." and api.payloads("music.local.command")[-1] == {"name": "Volume", "value": 0.4}
    system = {**base_data(), "music.state": {"online": True, "status": "Playing", "title": "B"}}
    box, api = toolbox(FakeApi(system))
    box.call("music_command", {"action": "pause"})
    assert api.payloads("music.command") == [{"name": "Pause", "value": None}] and not api.payloads("music.local.command")


def test_play_starts_nova_s_own_player_when_nothing_is_loaded():
    r, api = call("music_command", action="Play")
    assert r.ok and api.payloads("music.local.command") == [{"name": "Play", "value": None}]


def test_music_command_validation_and_no_player():
    assert not call("music_command", action="explode")[0].ok
    assert call("music_command", action="volume")[0].text == "Tell me a volume between 0 and 100."
    assert not call("music_command", action="volume", value=140)[0].ok
    none = {**base_data(), "music.local.state": Exception("The built-in player isn't available here."), "music.state": {"online": False}}
    assert toolbox(FakeApi(none))[0].call("music_command", {"action": "next"}).text == "No music player is running."


# ===================== storage =====================
def test_storage_cleanups_only_list():
    r, api = call("storage_cleanups")
    assert r.spoken.startswith("I can offer 2 cleanups: Trash and System logs.") and "needs administrator rights" in r.text and api.methods() == ["storage.catalog"]
    assert toolbox(FakeApi({**base_data(), "storage.catalog": []}))[0].call("storage_cleanups", {}).text == "There are no cleanups available on this computer."


# ===================== settings =====================
@pytest.mark.parametrize("name,value,key,stored", [("theme", "dark", "theme_source", "nova"), ("Theme", "system", "theme_source", "system"), ("performance", "efficient", "performance", "efficient"),
                                                   ("speech language", "hindi", "speech_languages", "hi"), ("speech_language", "both", "speech_languages", "en,hi"),
                                                   ("reply language", "english", "voice_language", "en")])
def test_set_setting_maps_spoken_words_to_the_stored_value(name, value, key, stored):
    r, api = call("set_setting", name=name, value=value)
    assert r.ok and api.payloads("settings.set") == [{"key": key, "value": stored}]


@pytest.mark.parametrize("name", ["api key", "mail_google_client_id", "lock", "lock_enabled", "stealth", "editor_cmd", "terminal_cmd", "recordings_dir", "owner_voice_only", "vault", "profile_name", "../x", "mic_source"])
def test_set_setting_refuses_everything_outside_the_whitelist(name):
    r, api = call("set_setting", name=name, value="1")
    assert not r.ok and "I can only change" in r.text and api.calls == []
    assert not call("get_setting", name=name)[0].ok


def test_set_setting_refuses_an_unknown_value_and_notes_the_restart():
    r, api = call("set_setting", name="theme", value="rainbow")
    assert not r.ok and "settings.set" not in api.methods()
    assert "next time NOVA starts" in call("set_setting", name="performance", value="low")[0].text


def test_get_setting_reads_only_the_named_whitelisted_key():
    r, api = call("get_setting", name="theme")
    assert r.text == "The theme setting is the desktop's colours." and api.methods() == ["settings.getAll"]
    assert call("get_setting", name="speech language")[0].text == "The speech language setting is English and Hindi."


# ===================== workspace =====================
def test_complete_task_matches_one_and_asks_when_two_match():
    r, api = call("complete_task", title="mom")
    assert r.spoken == "Marked Call mom as done." and api.payloads("tasks.done") == [{"provider": "google", "id": "t1"}]
    r, api = call("complete_task", title="buy")
    assert not r.ok and r.text == "Which task did you mean: Buy milk and Buy bread?" and "tasks.done" not in api.methods()


def test_delete_task_is_asked_first():
    box, api = toolbox()
    assert box.asks_first("delete_task", {"title": "mom"}) and box.describe("delete_task", {"title": "mom"}) == "Delete the task Call mom?"
    assert box.call("delete_task", {"title": "mom"}).ok and api.payloads("tasks.delete") == [{"provider": "google", "id": "t1"}]
    assert "couldn't find a task called ghost" in box.preflight("delete_task", {"title": "ghost"}).text


def test_no_signed_in_account_is_one_plain_sentence():
    box = toolbox(accounts=[])[0]
    assert box.call("complete_task", {"title": "x"}).text == "Sign in to Google or Microsoft on the Mail page first."
    no_status = {**base_data(), "mail.status": [{"id": "google", "connected": False}]}
    assert toolbox(FakeApi(no_status), accounts=None)[0].call("find_contact", {"name": "x"}).text.startswith("Sign in")


def test_accounts_come_from_the_mail_status_when_not_given():
    box, api = toolbox(accounts=None)
    assert box.call("find_contact", {"name": "tarun"}).ok and api.payloads("contacts.list") == [{"provider": "google", "query": "tarun"}]


def test_find_contact_speaks_email_and_phone():
    r, _ = call("find_contact", name="tarun")
    assert r.spoken == "Tarun Kumar: tarun@example.com, +91 98765 43210." and "tarun@example.com" in r.text
    none = {**base_data(), "contacts.list": []}
    assert toolbox(FakeApi(none))[0].call("find_contact", {"name": "zed"}).text == "I couldn't find zed in your contacts."


def test_create_event_parses_the_time_and_is_confirmed():
    box, api = toolbox()
    args = box.prepare("create_event", {"title": "Lunch with Priya", "start": "tomorrow at 1pm"})
    assert box.asks_first("create_event", args) and box.describe("create_event", args) == "Add the event Lunch with Priya on Thursday 3 December at 1:00 PM?"
    assert box.call("create_event", args).ok
    sent = api.payloads("cal.create")[0]
    assert sent["provider"] == "google" and sent["start"] == "2026-12-03T13:00:00+00:00" and sent["end"] == "2026-12-03T14:00:00+00:00"


def test_create_event_with_an_end_and_location_and_bad_times():
    box, api = toolbox()
    box.call("create_event", {"title": "Sync", "start": "friday at 11", "end": "12:30pm", "location": "Room 4"})
    sent = api.payloads("cal.create")[0]
    assert sent["end"].startswith("2026-12-04T12:30") and sent["location"] == "Room 4"
    assert box.call("create_event", {"title": "x", "start": "whenever"}).text == "Tell me when it starts, like tomorrow at 3pm."
    assert "after the start" in box.call("create_event", {"title": "x", "start": "friday at 3pm", "end": "2pm"}).text
    assert "Tell me when" in box.preflight("create_event", {"title": "x", "start": "later"}).text


def test_delete_event_finds_it_by_title_and_names_when():
    box, api = toolbox()
    assert box.describe("delete_event", {"title": "stand"}) == "Delete the event Standup on Thursday 3 December at 9:00 AM?"
    assert box.call("delete_event", {"title": "standup"}).spoken == "Deleted Standup." and api.payloads("cal.delete") == [{"provider": "google", "id": "e1"}]
    assert "couldn't find an event called ghost" in box.preflight("delete_event", {"title": "ghost"}).text
    twin = {**base_data(), "cal.list": [{"id": "1", "title": "Sync", "start": "2026-12-03T09:00:00Z", "allDay": False}, {"id": "2", "title": "Sync", "start": "2026-12-04T09:00:00Z", "allDay": False}]}
    r = toolbox(FakeApi(twin))[0].preflight("delete_event", {"title": "sync"})
    assert r.text.startswith("Which event did you mean: Sync on Thursday") and "Friday" in r.text


def test_an_error_from_one_account_does_not_hide_the_other():
    data = {**base_data(), "tasks.list": lambda p: Exception("Google said no") if p["provider"] == "google" else [{"id": "m1", "title": "Pay rent", "done": False}]}
    box = toolbox(FakeApi(data), accounts=["google", "microsoft"])[0]
    r = box.call("complete_task", {"title": "rent"})
    assert r.ok and "Pay rent" in r.text
    both_fail = {**base_data(), "tasks.list": Exception("Google said no")}
    assert toolbox(FakeApi(both_fail))[0].call("complete_task", {"title": "x"}).text == "Google said no."


# ===================== navigation =====================
@pytest.mark.parametrize("name,path", [("notes", "/notes/"), ("Web Apps", "/webapps/"), ("webapps", "/webapps/"), ("calendar", "/workspace/"), ("home", "/"), ("Settings", "/settings/"),
                                       ("docker", "/docker/"), ("meetings", "/meeting/"), ("projcts", "/projects/")])
def test_open_section_goes_to_the_right_page(name, path):
    went = []
    box, _ = toolbox(navigate=lambda p: went.append(p) or True)
    r = box.call("open_section", {"name": name})
    assert r.ok and went == [path]


def test_open_section_unknown_page_or_no_window():
    went = []
    box, _ = toolbox(navigate=lambda p: went.append(p) or True)
    assert not box.call("open_section", {"name": "casino"}).ok and went == []
    assert toolbox()[0].call("open_section", {"name": "notes"}).text == NOT_HERE
    assert toolbox(navigate=lambda p: False)[0].call("open_section", {"name": "notes"}).text == NOT_HERE


# ===================== spoken results are short =====================
def test_spoken_results_stay_short_even_for_long_content():
    long_note = {**base_data(), "notes.get": {"id": 1, "title": "Shopping", "body": "word " * 800}}
    r = toolbox(FakeApi(long_note))[0].call("read_note", {"title": "shopping"})
    assert len(r.spoken) <= 200 and len(r.text) <= 1500
    many = {**base_data(), "notes.list": [{"id": i, "title": f"Note number {i}", "pinned": False, "preview": "x" * 90} for i in range(40)]}
    r = toolbox(FakeApi(many))[0].call("list_notes", {})
    assert r.spoken.startswith("You have 40 notes. The latest are Note number 0, Note number 1 and Note number 2.") and len(r.spoken) <= 200
