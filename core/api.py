"""Every method the UI may call, with argument validation."""
import base64
import json
import os
import tempfile
import time
from pathlib import Path

from assistant import languages, voiceprint
from core import autostart, voice as voice_mod
from core.bridge import ApiError, Dispatcher, _bool, _int, _str
from core.docker_ctl import DockerCtl
from core.docker_info import docker_ps
from core import export, api_ai
from core.kwin import Stealth
from core.meeting_output import MeetingOutput
from core.secrets import SecretStore
from core.music import MusicClient, installed_players, SpectrumService, art_data_url, track_art, validate_prefs, DEFAULT_PREFS
from core.recording import discover_audio as _discover
from core.storage import UserCleaner, status as disk_status
from core.storage_files import FileAccess
from core.storage_jobs import HelperClient, StorageService, catalog
from core import deps as depmod
from core.vaults import VaultRegistry
from core.meeting import MeetingService
from core.recording import NullRecorder, RecordingStore, discover_audio, recordings_dir, set_recordings_dir
from core.system import open_path
from core.notes import NoteStore
from core.projects import Launcher, ProjectStore
from core.auth import Profile
from core.backgrounds import Backgrounds
from core.fs_browse import FolderBrowser
from core.db import default_path
from core.library import MusicLibrary
from core.localplayer import valid_command
from core.bluetooth import Bluetooth
from core.notes_style import NotesStyle
from assistant.mic import CLEAN_MIC, list_inputs, play_test, record_test
from core.settings import Settings
from core.mail import MailService
from core.drive import Drive
from core.drive_api import reg_drive_extras
from core.workspace import Workspace
from core.ws_tasks import TasksService, register_tasks as _register_tasks
from core.ws_contacts import Contacts
from core.ws_calendar import Calendar
from core.webapps import WebAppStore
from core.system import safe_argv
from core.workflow_runner import SystemActions, WorkflowRunner, WorkflowService
from core.workflows import TEMPLATES, WorkflowError, WorkflowStore, validate_steps


FILE_HOSTS = ("drive.google.com", "docs.google.com", "sheets.google.com", "slides.google.com", "sharepoint.com", "onedrive.live.com", "1drv.ms", "office.com", "live.com")


def _open_https(url: str) -> None:
    import webbrowser
    if url.startswith("https://"):
        webbrowser.open(url)


def _open_web(url: str) -> None:
    import webbrowser
    if url.startswith(("https://", "http://")):
        webbrowser.open(url)


def _open_file_link(url: str) -> None:
    """Open the link of a Drive/OneDrive file: only https, only Google and Microsoft's own file sites, no whitespace."""
    from urllib.parse import urlsplit
    host = (urlsplit(url).hostname or "").lower() if not any(c.isspace() for c in url) else ""
    if any(host == h or host.endswith("." + h) for h in FILE_HOSTS):
        _open_https(url)


def _strs(p: dict, key: str, default=None) -> list:
    v = p.get(key, default)
    if not isinstance(v, list) or not all(isinstance(x, str) for x in v):
        raise ApiError(f"'{key}' must be a list of strings")
    return v


def _dict(p: dict, key: str) -> dict:
    v = p.get(key)
    if not isinstance(v, dict):
        raise ApiError(f"'{key}' must be an object")
    return v


def _ids_or_id(p: dict) -> list:
    return _strs(p, "ids") if "ids" in p else [_str(p, "id")]


MAIL_ACTIONS = {"archive": "archive", "unarchive": "move_to_inbox", "spam": "report_spam", "notSpam": "not_spam", "star": "star", "unstar": "unstar",
                "important": "mark_important", "read": "mark_read", "unread": "mark_unread", "trash": "trash", "untrash": "untrash", "delete": "delete_forever"}


def _mail_action(mail, provider: str, action: str, ids: list) -> None:
    if action not in MAIL_ACTIONS:
        raise ApiError("Unknown mail action")
    getattr(mail, MAIL_ACTIONS[action])(provider, ids)


def _note_item(n: dict) -> dict:
    return {"id": n["id"], "title": n["title"], "pinned": bool(n["pinned"]),
            "preview": " ".join(n["body"].split())[:120], "updatedAt": n["updated_at"]}


API_VERSION = 18   # bump together with web/lib/version.ts whenever the UI<->engine contract changes


def build_dispatcher(db, launcher_path: str = "nova", actions=None, recorder=None, meeting=None,
                     vaults=None, music=None, spectrum=None, storage=None, secrets=None, stealth=None,
                     ai_deps=None, docker=None, restart=None, authenticate=None, library=None, local_player=None,
                     bluetooth=None, files=None, webapps_host=None, mail=None, workspace=None, drive=None) -> Dispatcher:
    d = Dispatcher()
    notes, settings = NoteStore(db), Settings(db)
    profile = Profile(settings, authenticate) if authenticate else Profile(settings)
    d.gate = profile.gate
    projects, launcher = ProjectStore(db), Launcher(settings)
    wf_store = WorkflowStore(db)
    service = WorkflowService(wf_store, WorkflowRunner(actions or SystemActions(projects, launcher, notes)))
    meeting = meeting or MeetingService(db)
    recorder = recorder or NullRecorder()
    recordings = RecordingStore(db)
    ai_ctx = {}
    output = MeetingOutput(db, meeting, notes, recordings, lambda: ai_ctx["buffer"].lines(), host=lambda: profile.name)
    deps = depmod.Deps(settings)
    depmod.DEFAULT = deps
    vaults = vaults or VaultRegistry(settings, which=deps.which, data_dir=default_path().parent)
    d.vaults = vaults
    music = music or MusicClient()
    bluetooth = bluetooth or Bluetooth()
    spectrum = spectrum or SpectrumService(lambda: _discover()["monitor"])
    storage = storage or StorageService(UserCleaner(), HelperClient())
    files = files or FileAccess()
    stealth = stealth or Stealth()
    docker = docker or DockerCtl(settings=settings, find=lambda: deps.find("docker"))
    secrets = secrets or SecretStore()
    reg = d.register

    # ---- app + settings
    reg("app.ping", lambda p: {"pong": True, "api": API_VERSION})

    def app_restart(p):
        if restart is None:
            raise ApiError("Restarting from here isn't available. Quit NOVA from the tray and start it again.")
        restart()

    reg("app.restart", app_restart)

    reg("profile.get", lambda p: profile.state())
    reg("profile.setup", lambda p: profile.setup(p.get("name"), bool(p.get("lock"))))
    reg("profile.update", lambda p: profile.update(p.get("name"), p.get("lock") if isinstance(p.get("lock"), bool) else None))
    reg("profiles.list", lambda p: profile.profiles())
    reg("profile.add", lambda p: profile.add(p.get("name"), bool(p.get("lock"))))
    reg("profile.switch", lambda p: profile.switch(p.get("name")))
    reg("profile.remove", lambda p: profile.remove(p.get("name")))
    reg("auth.unlock", lambda p: profile.unlock(p.get("password"), p.get("name") if isinstance(p.get("name"), str) else None))
    reg("auth.lock", lambda p: profile.lock())

    def apply_recordings_dir() -> None:
        """Use the saved folder; a folder that has gone missing or unwritable falls back to the default instead of failing."""
        try:
            set_recordings_dir(settings.get("recordings_dir"))
        except ValueError:
            set_recordings_dir(None)

    apply_recordings_dir()

    def settings_all(p):
        s = settings.all()
        return {"editor_cmd": s["editor_cmd"], "terminal_cmd": s["terminal_cmd"],
                "start_in_tray": autostart.is_enabled(), "launcher": launcher_path,
                "stealth": settings.get("stealth") != "0", "mic_source": settings.get("mic_source"),
                "speech_languages": languages.normalise(settings.get("speech_languages")),
                "owner_voice_only": settings.get("owner_voice_only") == "1",
                "voice_language": languages.normalise_reply(settings.get("voice_language")),
                "voice_speaker": voice_mod.saved_voice(settings),
                "performance": "full" if settings.get("performance") == "full" else "efficient",
                "theme_source": "nova" if settings.get("theme_source") == "nova" else "system",
                "assistant_brain": "provider" if settings.get("assistant_brain") == "provider" else "nova",
                "assistant_cloud": settings.get("assistant_local_only") != "1", "listen_always": settings.get_bool("listen_always"),
                "recordings_dir": str(recordings_dir()), "recordings_dir_custom": bool(settings.get("recordings_dir"))}

    def settings_set(p):
        key = _str(p, "key")
        if key == "start_in_tray":
            autostart.set_enabled(_bool(p, "value"), launcher_path)
        elif key == "stealth":
            on = _bool(p, "value")
            result = stealth.enable() if on else stealth.disable()
            if not result["ok"]:
                raise ApiError(result["message"])
            settings.set("stealth", "1" if on else "0")
        elif key == "recordings_dir":
            value = _str(p, "value").strip()
            set_recordings_dir(value)          # raises with a plain-language reason when the folder can't be used
            settings.set("recordings_dir", value)
        elif key == "mic_source":
            value = _str(p, "value").strip()
            if value and not any(i["name"] == value for i in list_inputs()):
                raise ApiError("That microphone isn't connected")
            settings.set("mic_source", value)
        elif key == "speech_languages":
            value = _str(p, "value").strip()
            if value not in languages.CHOICES:
                raise ApiError("Nova understands English and Hindi only")
            settings.set("speech_languages", value)
        elif key in ("performance", "theme_source"):
            value = _str(p, "value").strip()
            if value not in {"performance": ("efficient", "full"), "theme_source": ("system", "nova")}[key]:
                raise ApiError("Unknown choice")
            settings.set(key, value)
        elif key == "assistant_brain":
            value = _str(p, "value").strip()
            if value not in ("nova", "provider"):
                raise ApiError("Unknown choice")
            settings.set(key, value)                          # live: the next request already uses it
        elif key == "assistant_cloud":
            settings.set("assistant_local_only", "0" if _bool(p, "value") else "1")
        elif key == "listen_always":
            settings.set(key, "1" if _bool(p, "value") else "0")      # applies the next time NOVA starts
        elif key == "voice_speaker":
            voice_mod.choose_voice(settings, p.get("value"))          # live: the next sentence she speaks uses it
        elif key == "voice_language":
            value = _str(p, "value").strip()
            if value not in ("en", "hi"):
                raise ApiError("Nova speaks English or Hindi only")
            settings.set("voice_language", value)
        elif key == "owner_voice_only":
            on = _bool(p, "value")
            if on and not voiceprint.enrolled():
                raise ApiError("Record your voice first")
            settings.set("owner_voice_only", "1" if on else "0")
        elif key in ("editor_cmd", "terminal_cmd"):
            v = _str(p, "value").strip()
            if len(v) > 200:
                raise ApiError("Command is too long")
            safe_argv(v)
            settings.set(key, v)
        else:
            raise ApiError("Unknown setting")
        return settings_all(p)

    def mic_list(p):
        inputs = list_inputs()
        for i in inputs:
            i["clean"] = i["name"] == CLEAN_MIC
        return {"inputs": inputs, "selected": settings.get("mic_source")}

    def theme_system(p):
        from core import systheme
        return systheme.current()

    def voice_status(p):
        return {"enrolled": voiceprint.enrolled(), "model": voiceprint.model_path().is_file(), "on": settings.get("owner_voice_only") == "1",
                "sentences": list(voiceprint.SENTENCES)}

    def voice_enrol(p):
        r = voiceprint.enrol_from_mic(settings.get("mic_source"), say=lambda _t: None)
        if not r["ok"]:
            raise ApiError(r["message"])
        return {**r, **voice_status(p)}

    def voice_forget(p):
        voiceprint.forget()
        settings.set("owner_voice_only", "0")
        return voice_status(p)

    def mic_test(p):
        name = _str(p, "source", "").strip()
        if name and not any(i["name"] == name for i in list_inputs()):
            raise ApiError("That microphone isn't connected")
        return record_test(name or settings.get("mic_source"), _int(p, "seconds") if "seconds" in p else 4)

    def mic_play(p):
        if not play_test():
            raise ApiError("There is no recording to play yet")
        return {"ok": True}

    reg("theme.system", theme_system)
    reg("voice.status", voice_status)
    reg("voice.enrol", voice_enrol)
    reg("voice.forget", voice_forget)
    reg("mic.list", mic_list)
    reg("mic.test", mic_test)
    reg("mic.play", mic_play)
    reg("voice.list", lambda p: voice_mod.voice_list(voice_mod.saved_voice(settings)))
    reg("settings.getAll", settings_all)
    reg("settings.set", settings_set)

    # ---- required programs (find / locate / install)
    reg("deps.list", lambda p: deps.list())
    reg("deps.search", lambda p: {"found": deps.search(_str(p, "id"))})
    reg("deps.locate", lambda p: deps.locate(_str(p, "id"), p.get("path")))
    reg("deps.forget", lambda p: deps.forget(_str(p, "id")))
    reg("deps.install", lambda p: deps.install(_str(p, "id")))
    reg("deps.installStatus", lambda p: deps.install_status())

    # ---- notes
    def get_note(p):
        n = notes.get(_int(p, "id"))
        if not n:
            raise ApiError("Note not found")
        return {**_note_item(n), "body": n["body"]}

    def update_note(p):
        notes.update(_int(p, "id"), _str(p, "title"), _str(p, "body"))
        return {"updatedAt": notes.get(p["id"])["updated_at"]}

    reg("notes.list", lambda p: [_note_item(n) for n in notes.list(_str(p, "query", ""), _int(p, "limit") if "limit" in p else 0)])
    reg("notes.get", get_note)
    reg("notes.create", lambda p: {"id": notes.create(_str(p, "title", ""), _str(p, "body", ""))})
    reg("notes.update", update_note)
    reg("notes.setPinned", lambda p: notes.set_pinned(_int(p, "id"), _bool(p, "pinned")))
    reg("notes.delete", lambda p: notes.delete(_int(p, "id")))

    db_dir = Path(db.path).parent if db.path != ":memory:" else Path(tempfile.mkdtemp(prefix="nova-test-"))
    bgs = Backgrounds(settings, db_dir / "backgrounds")
    reg("bg.current", lambda p: bgs.current())
    reg("bg.list", lambda p: bgs.list())
    reg("bg.add", lambda p: bgs.add(p.get("name"), p.get("data"), p.get("thumb")))
    reg("bg.get", lambda p: bgs.get(_str(p, "id")))
    reg("bg.select", lambda p: bgs.select(p.get("id") if isinstance(p.get("id"), str) else None))
    reg("bg.delete", lambda p: bgs.delete(_str(p, "id")))
    reg("bg.prefs", lambda p: bgs.prefs({k: p[k] for k in ("dim", "blur") if k in p}))

    folders = FolderBrowser()
    library = library or MusicLibrary(settings, folders, index_path=default_path().parent / "music_index.json")
    reg("fs.list", lambda p: folders.list(_str(p, "path", ""), bool(p.get("hidden")), bool(p.get("files"))))
    reg("fs.search", lambda p: folders.search(_str(p, "query", ""), _str(p, "path", ""), bool(p.get("hidden"))))

    note_style = NotesStyle(settings)

    def set_note_style(p):
        try:
            return note_style.set({k: v for k, v in p.items()})
        except ValueError as e:
            raise ApiError(f"That value isn't allowed for “{e}”.")

    reg("notes.style", lambda p: note_style.get())
    reg("notes.setStyle", set_note_style)

    # ---- projects + docker
    def project_or_404(p):
        pr = projects.get(_int(p, "id"))
        if not pr:
            raise ApiError("Project not found")
        return pr

    def save_project(p):
        pid = _int(p, "id") if p.get("id") is not None else None
        return {"id": projects.save(p, pid)}

    reg("projects.list", lambda p: projects.list())
    reg("projects.save", save_project)
    reg("projects.delete", lambda p: projects.delete(_int(p, "id")))
    reg("projects.setPinned", lambda p: projects.set_pinned(_int(p, "id"), _bool(p, "pinned")))
    reg("projects.start", lambda p: launcher.start(project_or_404(p)))
    reg("docker.ps", lambda p: docker_ps(find=lambda: deps.find("docker")))
    reg("docker.overview", lambda p: docker.overview())
    reg("docker.stats", lambda p: docker.stats())
    reg("docker.fixAccess", lambda p: docker.fix_access())
    reg("docker.fixStatus", lambda p: docker.fix_status())
    reg("docker.logs", lambda p: docker.logs(_str(p, "id"), _int(p, "tail") if "tail" in p else 200))
    reg("docker.inspect", lambda p: docker.inspect(_str(p, "id")))
    reg("docker.action", lambda p: docker.action(_str(p, "action"), _str(p, "id"), bool(p.get("force", False))))
    reg("docker.prune", lambda p: docker.prune(_str(p, "what")))
    reg("docker.shell", lambda p: docker.shell(_str(p, "id")))

    # ---- workflows
    def save_workflow(p):
        wid = _int(p, "id") if p.get("id") is not None else None
        return {"id": wf_store.save(p.get("name"), p.get("description", ""), p.get("steps"), wid)}

    def validate(p):
        try:
            validate_steps(p.get("steps"))
            return {"valid": True, "errors": []}
        except WorkflowError as e:
            return {"valid": False, "errors": e.errors}

    def run_status(p):
        run_id = _int(p, "runId") if p.get("runId") is not None else service.latest
        if run_id is None:
            return None
        return service.status(run_id, _int(p, "since") if "since" in p else 0)

    reg("workflows.list", lambda p: wf_store.list())
    reg("workflows.templates", lambda p: TEMPLATES)
    reg("workflows.save", save_workflow)
    reg("workflows.delete", lambda p: wf_store.delete(_int(p, "id")))
    reg("workflows.validate", validate)
    reg("workflows.run", lambda p: {"runId": service.start(_int(p, "id"))})
    reg("workflows.status", run_status)
    reg("workflows.stop", lambda p: service.stop(_int(p, "runId")))

    # ---- meetings
    reg("meeting.state", lambda p: meeting.state())
    def meeting_start(p):
        ids = p.get("noteIds", [])
        if not isinstance(ids, list):
            raise ApiError("'noteIds' must be a list")
        buffer = ai_ctx["buffer"]
        buffer.clear()  # a new meeting starts with a clean transcript
        return meeting.start(_str(p, "title", ""), _str(p, "agenda", ""), _str(p, "context", ""), ids)

    def prep_get(p):
        return meeting.prep(_int(p, "id"))

    def prep_set(p):
        sid = _int(p, "id")
        meeting.set_prep(sid, p.get("agenda"), p.get("context"))
        for n in p.get("attach", []) or []:
            meeting.attach(sid, n)
        for n in p.get("detach", []) or []:
            meeting.detach(sid, _int({"n": n}, "n"))
        return meeting.prep(sid)

    reg("meeting.start", meeting_start)
    reg("meeting.prep", prep_get)
    reg("meeting.setPrep", prep_set)
    reg("meeting.pause", lambda p: meeting.pause())
    reg("meeting.resume", lambda p: meeting.resume())
    def meeting_stop(p):
        if recorder.state()["status"] in ("starting", "recording"):
            recorder.stop()  # a meeting's recording ends with it
        ai_ctx["listen"].stop()
        res = meeting.stop()
        cfg = ai_ctx["config"]()
        try:   # automatic: Notes entry + Markdown file next to the recording, nothing to remember
            res.update(output.finish(res["sessionId"], cfg["saveTranscript"]))
        except OSError as e:
            res["outputError"] = f"Could not save the meeting files: {e.strerror or e}"
        ai_ctx["last_stop"] = {**res, "title": meeting.session(res["sessionId"])["title"], "at": time.time()}
        return res

    reg("meeting.stop", meeting_stop)
    reg("meeting.lastStop", lambda p: ai_ctx.get("last_stop"))   # lets any window show "saved" after a stop from the pill
    reg("meeting.addNote", lambda p: meeting.add_note(_str(p, "text")))
    reg("meeting.sessions", lambda p: meeting.sessions())
    reg("meeting.session", lambda p: meeting.session(_int(p, "id")))
    reg("meeting.deleteSession", lambda p: meeting.delete_session(_int(p, "id")))

    # ---- recording (paths always come from the DB, never from the UI)
    def rec_path(p):
        r = recordings.get(_int(p, "id"))
        if not r or not r["path"] or not os.path.isfile(r["path"]):
            raise ApiError("Recording file not found")
        return r["path"]

    def start_recording(p):
        sid = _int(p, "sessionId") if p.get("sessionId") is not None else None
        stem = meeting.session(sid)["fileStem"] if sid is not None else ""   # pairs the video with the meeting's .md
        return recorder.start({"mode": _str(p, "mode", "screen"), "audio": _str(p, "audio", "none"),
                               "title": _str(p, "title", "Recording"), "window": _str(p, "window", ""),
                               "sessionId": sid, "stem": stem, "remember": bool(p.get("remember", False))})

    reg("recording.devices", lambda p: discover_audio())
    reg("recording.start", start_recording)
    reg("recording.stop", lambda p: recorder.stop())
    reg("recording.screenMemory", lambda p: {"remembered": recorder.remembered()})
    reg("recording.forgetScreen", lambda p: recorder.forget_screen())
    reg("recording.state", lambda p: recorder.state())
    reg("recording.list", lambda p: recordings.list(_int(p, "sessionId") if p.get("sessionId") is not None else None))
    reg("recording.open", lambda p: open_path(rec_path(p)))
    reg("recording.openFolder", lambda p: open_path(os.path.dirname(rec_path(p))))
    reg("recording.forget", lambda p: recordings.forget(_int(p, "id")))

    # ---- export
    def export_meeting(p):
        res = output.finish(_int(p, "id"), ai_ctx["config"]()["saveTranscript"])  # re-generates the same files
        return {"path": res["exportPath"], "noteId": res["noteId"]}

    reg("export.meeting", export_meeting)
    reg("export.notes", lambda p: {"path": export.export_notes(notes.list())})
    reg("export.openFolder", lambda p: open_path(str(recordings_dir())))   # the folder chosen in Settings

    # ---- music (any MPRIS player)
    art_cache = {}

    def music_state(p):
        st = music.state()
        st.pop("artUrl", None)
        st.pop("url", None)
        return st

    def music_art(p):
        st = music.state()
        key = st.get("artKey", "")
        if key not in art_cache:
            art_cache.clear()
            art_cache[key] = art_data_url(st.get("artUrl", "")) or track_art(st.get("url", ""))
        return {"dataUrl": art_cache[key]}

    def music_command(p):
        v = p.get("value")
        music.command(_str(p, "name"), v)

    def prefs_get(p):
        raw = settings.get("music_prefs")
        try:
            return validate_prefs(json.loads(raw)) if raw else dict(DEFAULT_PREFS)
        except (ValueError, ApiError, Exception):  # noqa: BLE001 - corrupt prefs fall back to defaults
            return dict(DEFAULT_PREFS)

    def prefs_set(p):
        prefs = validate_prefs(p.get("prefs"))
        settings.set("music_prefs", json.dumps(prefs))
        return prefs

    def pick_player(p):
        bus = p.get("bus") if isinstance(p.get("bus"), str) else None
        music.select(bus)
        settings.set("music_player", bus or "")
        return music.state().get("bus", "")

    saved = settings.get("music_player")
    if saved:
        music.selected = saved          # used only while that player is still running (see MusicClient.player)

    reg("music.players", lambda p: music.players())
    reg("music.selectPlayer", pick_player)
    reg("music.state", music_state)
    reg("music.art", music_art)
    reg("music.command", music_command)
    reg("music.openPlayer", lambda p: music.open_player(p.get("id") if isinstance(p.get("id"), str) else None))
    reg("music.library.get", lambda p: library.get())
    reg("music.library.addRoot", lambda p: library.add_root(p.get("path")))
    reg("music.library.removeRoot", lambda p: library.remove_root(p.get("path")))
    reg("music.library.rescan", lambda p: library.rescan())
    reg("music.library.discover", lambda p: library.discover())

    def library_art(p):
        got = library.art_for(_str(p, "id"))
        return {"dataUrl": "data:image/jpeg;base64," + base64.b64encode(got[0]).decode() if got else None}

    def local_command(p):
        if local_player is None:
            raise ApiError("The built-in player isn't available here.")
        if not valid_command(p.get("name"), p.get("value")):
            raise ApiError("Unsupported command")
        local_player.command(p["name"], p.get("value"))

    reg("music.library.art", library_art)
    reg("music.local.state", lambda p: local_player.state() if local_player else {"online": False})
    reg("music.local.command", local_command)

    def set_all_outputs(p):
        on = _bool(p, "value")
        settings.set("music_all_outputs", "1" if on else "0")
        if local_player is not None:
            local_player.command("AllOutputs", on)
        return {"value": on}

    if local_player is not None and settings.get_bool("music_all_outputs"):
        local_player.command("AllOutputs", True)
    reg("music.allOutputs.get", lambda p: {"value": settings.get_bool("music_all_outputs")})
    reg("music.allOutputs.set", set_all_outputs)
    reg("bluetooth.status", lambda p: bluetooth.status())
    reg("bluetooth.setProxy", lambda p: bluetooth.set_proxy(_bool(p, "value")))
    reg("music.installed", lambda p: [{"id": a["id"], "name": a["name"]} for a in installed_players()])
    reg("music.spectrum", lambda p: spectrum.poll())
    reg("music.prefs.get", prefs_get)
    reg("music.prefs.set", prefs_set)

    # ---- private vaults: several, each with its own password. Kinds: "nova" (NOVA's own encrypted vault) and "cryfs".
    # Passwords only ever travel to the vault code for key derivation (or to cryfs's stdin); they are never stored or logged.
    def vid(p):
        return _str(p, "id")

    def vfiles(p):
        return vaults.files(vid(p))

    reg("vault.list", lambda p: vaults.list())
    reg("vault.status", lambda p: vaults.status(vid(p)))
    reg("vault.unlock", lambda p: vaults.unlock(vid(p), p.get("password")))
    reg("vault.lock", lambda p: vaults.lock(vid(p)))
    reg("vault.busy", lambda p: {"files": vaults.busy_files(vid(p))})
    reg("vault.open", lambda p: vaults.open_folder(vid(p)))
    reg("vault.create", lambda p: vaults.create_nova(p.get("name"), _str(p, "folder", ""), p.get("password")))
    reg("vault.addCryfs", lambda p: vaults.add_cryfs(p.get("name"), _str(p, "folder"), _str(p, "mount", "")))
    reg("vault.discover", lambda p: vaults.discover())
    reg("vault.rename", lambda p: vaults.rename(vid(p), p.get("name")))
    reg("vault.remove", lambda p: vaults.remove(vid(p)))
    reg("vault.setLocation", lambda p: vaults.set_location(vid(p), p.get("vault"), p.get("mount")))
    reg("vault.changePassword", lambda p: vaults.change_password(vid(p), p.get("current"), p.get("password")))
    reg("vault.files.list", lambda p: vfiles(p).list(_str(p, "path", ""), bool(p.get("hidden", False))))
    reg("vault.files.preview", lambda p: vfiles(p).preview(_str(p, "path")))
    reg("vault.files.open", lambda p: vfiles(p).open(_str(p, "path")))
    reg("vault.files.mkdir", lambda p: vfiles(p).mkdir(_str(p, "path", ""), _str(p, "name")))
    reg("vault.files.rename", lambda p: vfiles(p).rename(_str(p, "path"), _str(p, "name")))
    reg("vault.files.delete", lambda p: vfiles(p).delete(_str(p, "path")))
    reg("vault.files.import", lambda p: vfiles(p).import_files(_str(p, "path", ""), p.get("sources"), bool(p.get("removeOriginals", False))))
    reg("vault.files.export", lambda p: vfiles(p).export(p.get("paths"), _str(p, "folder", "")))

    # ---- storage guardian
    def storage_start(p):
        acts = p.get("actions", [])
        if not isinstance(acts, list) or not all(isinstance(a, str) for a in acts):
            raise ApiError("'actions' must be a list of names")
        return {"jobId": storage.start(_str(p, "kind"), acts, bool(p.get("dry", False)), bool(p.get("deep", False)))}

    def storage_job(p):
        return storage.status(_int(p, "jobId") if p.get("jobId") is not None else None,
                              _int(p, "since") if "since" in p else 0)

    def open_containing(p):
        target = files.resolve(_str(p, "path"))
        if not os.path.lexists(target):
            raise ApiError("Path not available")
        open_path(str(target.parent))

    def storage_largest(p):
        return files.largest(p.get("path") or None, _int(p, "minMb") if "minMb" in p else 100, _int(p, "limit") if "limit" in p else 40)

    def storage_delete(p):
        paths = p.get("paths")
        if not isinstance(paths, list):
            raise ApiError("'paths' must be a list")
        return files.delete(paths, _str(p, "mode"))

    reg("storage.catalog", lambda p: catalog())
    reg("storage.disks", lambda p: disk_status())
    reg("storage.helper", lambda p: {"problem": storage.helper.problem()})
    reg("storage.start", storage_start)
    reg("storage.job", storage_job)
    reg("storage.stop", lambda p: storage.stop(_int(p, "jobId")))
    reg("storage.roots", lambda p: files.roots())
    reg("storage.browse", lambda p: files.browse(p.get("path") or None))
    reg("storage.largest", storage_largest)
    reg("storage.delete", storage_delete)
    reg("storage.openFolder", open_containing)

    # ---- AI assistant, dictation, live transcription
    ai_ctx.update(api_ai.register(reg, db, settings, secrets, meeting, **(ai_deps or {})))
    for sid in getattr(meeting, "recovered", []):   # meetings interrupted by a crash still get their notes saved
        try:
            output.finish(sid)
        except Exception:  # noqa: BLE001
            pass
    # ---- Web Apps: websites opened as apps inside NOVA (each with its own saved login)
    webapps = WebAppStore(settings)
    mail = mail or MailService(settings, secrets, open_url=_open_https, open_link=_open_web, open_path=open_path)
    workspace, drive = workspace or Workspace(mail), drive or Drive(mail)
    contacts = Contacts(mail)
    host = webapps_host

    def need_host():
        if host is None:
            raise ApiError("Web Apps need the NOVA window")
        return host

    def wa_item(a):
        return {"id": a.id, "name": a.name, "url": a.url, "host": a.host, "open": bool(host and host.is_open(a.id)), "chrome": bool(host and host.uses_chrome(a.id))}

    def wa_show(p):
        need_host().show_app(_str(p, "id"), _int(p, "x"), _int(p, "y"), _int(p, "w"), _int(p, "h"))
        return {}

    def wa_remove(p):
        app_id = _str(p, "id")
        if host is not None:
            host.forget(app_id)
        return {"removed": webapps.remove(app_id)}

    def wa_nav(p):
        action = _str(p, "action")
        if action not in ("back", "forward", "reload", "home"):
            raise ApiError("Unknown action")
        need_host().navigate(_str(p, "id"), action)
        return {}

    if host is not None:
        host.set_lock_check(lambda: profile.lock_enabled and not profile.unlocked)

    def lock_now(p):
        result = profile.lock()
        if host is not None:
            host.hide_all()                     # the tabs float above NOVA's page: hide them before the lock screen appears
        return result

    reg("auth.lock", lock_now)                  # replaces the plain registration above
    reg("mail.status", lambda p: mail.status())
    reg("mail.configure", lambda p: mail.configure(_str(p, "provider"), _str(p, "clientId"), _str(p, "clientSecret", "")))
    reg("mail.connect", lambda p: mail.connect(_str(p, "provider")))
    reg("mail.disconnect", lambda p: mail.disconnect(_str(p, "provider")))
    reg("mail.list", lambda p: mail.list(_str(p, "provider"), _str(p, "query", ""), _str(p, "page", "")))
    reg("mail.search", lambda p: mail.search(_str(p, "provider"), _str(p, "label", "INBOX"), _str(p, "query", ""), _str(p, "page", "")))
    reg("mail.get", lambda p: mail.get(_str(p, "provider"), _str(p, "id"), p.get("images") is True))
    reg("mail.thread", lambda p: mail.thread(_str(p, "provider"), _str(p, "id"), p.get("images") is True))
    reg("mail.labels", lambda p: mail.labels(_str(p, "provider")))
    reg("mail.unreadCounts", lambda p: mail.unread_counts(_str(p, "provider"), _strs(p, "ids") if "ids" in p else None))
    reg("mail.labelCreate", lambda p: mail.create_label(_str(p, "provider"), _str(p, "name")))
    reg("mail.labelRename", lambda p: mail.rename_label(_str(p, "provider"), _str(p, "id"), _str(p, "name")))
    reg("mail.labelDelete", lambda p: (mail.delete_label(_str(p, "provider"), _str(p, "id")), {})[1])
    reg("mail.modify", lambda p: (mail.modify(_str(p, "provider"), _strs(p, "ids"), _strs(p, "add", []), _strs(p, "remove", [])), {})[1])
    reg("mail.markRead", lambda p: (mail.mark_read(_str(p, "provider"), _ids_or_id(p), p.get("read") is not False), {})[1])
    reg("mail.trash", lambda p: (mail.trash(_str(p, "provider"), _ids_or_id(p)), {})[1])
    reg("mail.action", lambda p: (_mail_action(mail, _str(p, "provider"), _str(p, "action"), _ids_or_id(p)), {})[1])
    reg("mail.context", lambda p: mail.compose_context(_str(p, "provider"), _str(p, "id"), _str(p, "mode")))
    reg("mail.reply", lambda p: mail.reply(_str(p, "provider"), _str(p, "id"), _str(p, "body", ""), p.get("replyAll") is True))
    reg("mail.forward", lambda p: mail.forward(_str(p, "provider"), _str(p, "id"), _str(p, "to"), _str(p, "body", "")))
    reg("mail.send", lambda p: mail.send_message(_str(p, "provider"), _dict(p, "draft")) if "draft" in p
        else (mail.send(_str(p, "provider"), _str(p, "to"), _str(p, "subject", ""), _str(p, "body", "")), {})[1])
    reg("mail.draftSave", lambda p: mail.save_draft(_str(p, "provider"), _dict(p, "draft")))
    reg("mail.drafts", lambda p: mail.drafts(_str(p, "provider"), _str(p, "page", "")))
    reg("mail.draftGet", lambda p: mail.get_draft(_str(p, "provider"), _str(p, "id")))
    reg("mail.draftDelete", lambda p: (mail.delete_draft(_str(p, "provider"), _str(p, "id")), {})[1])
    reg("mail.attachment", lambda p: mail.save_attachment(_str(p, "provider"), _str(p, "id"), _str(p, "attachmentId", ""), _str(p, "filename", "attachment"),
                                                          _str(p, "folder", ""), _str(p, "partId", "")))
    reg("mail.openSaved", lambda p: (mail.open_saved(_str(p, "path")), {})[1])
    reg("mail.openLink", lambda p: (mail.open_link(_str(p, "url")), {})[1])
    reg("mail.signature", lambda p: {"signature": mail.signature()})
    reg("mail.setSignature", lambda p: {"signature": mail.set_signature(_str(p, "signature", ""))})
    calendar = Calendar(mail)
    reg("cal.calendars", lambda p: calendar.calendars(_str(p, "provider")))
    reg("cal.list", lambda p: calendar.events(_str(p, "provider"), _str(p, "start"), _str(p, "end"), p.get("calendarIds")))
    reg("cal.get", lambda p: calendar.get(_str(p, "provider"), _str(p, "id"), _str(p, "calendarId", "primary")))
    reg("cal.create", lambda p: calendar.create(_str(p, "provider"), p))
    reg("cal.update", lambda p: calendar.update(_str(p, "provider"), _str(p, "id"), p))
    reg("cal.delete", lambda p: (calendar.delete(_str(p, "provider"), _str(p, "id"), _str(p, "calendarId", "primary"), _str(p, "scope", "this"), bool(p.get("notify"))), {})[1])
    reg("cal.quickAdd", lambda p: calendar.quick_add(_str(p, "provider"), _str(p, "text"), _str(p, "calendarId", "primary")))
    reg("cal.search", lambda p: calendar.search(_str(p, "provider"), _str(p, "query"), p.get("calendarIds"), _str(p, "start", ""), _str(p, "end", "")))
    reg("cal.respond", lambda p: calendar.respond(_str(p, "provider"), _str(p, "id"), _str(p, "response"), _str(p, "calendarId", "primary")))
    _register_tasks(reg, TasksService(workspace._m))
    reg("contacts.list", lambda p: contacts.list(_str(p, "provider"), _str(p, "query", ""), _str(p, "label", "")))
    reg("contacts.get", lambda p: contacts.get(_str(p, "provider"), _str(p, "id")))
    reg("contacts.create", lambda p: contacts.create(_str(p, "provider"), _dict(p, "fields")))
    reg("contacts.update", lambda p: contacts.update(_str(p, "provider"), _str(p, "id"), _dict(p, "fields")))
    reg("contacts.delete", lambda p: (contacts.delete(_str(p, "provider"), _str(p, "id")), {})[1])
    reg("contacts.merge", lambda p: contacts.merge(_str(p, "provider"), _strs(p, "ids")))
    reg("contacts.labels", lambda p: contacts.labels(_str(p, "provider")))
    reg("contacts.labelCreate", lambda p: contacts.label_create(_str(p, "provider"), _str(p, "name")))
    reg("contacts.labelRename", lambda p: (contacts.label_rename(_str(p, "provider"), _str(p, "id"), _str(p, "name")), {})[1])
    reg("contacts.labelDelete", lambda p: (contacts.label_delete(_str(p, "provider"), _str(p, "id")), {})[1])
    reg("contacts.labelMembers", lambda p: (contacts.label_members(_str(p, "provider"), _str(p, "id"), _strs(p, "add", []), _strs(p, "remove", [])), {})[1])
    reg("files.list", lambda p: drive.files(_str(p, "provider"), _str(p, "query", ""), _str(p, "folder", ""), _str(p, "page", ""), _str(p, "kind", ""),
                                            _str(p, "scope", "mydrive"), _str(p, "order", "")))
    reg("files.download", lambda p: {"path": str(drive.download(_str(p, "provider"), _str(p, "id")))})
    reg("files.open", lambda p: (_open_file_link(_str(p, "url")), {})[1])
    reg_drive_extras(reg, drive, _str)
    reg("docs.append", lambda p: (drive.doc_append(_str(p, "id"), _str(p, "text")), {})[1])
    reg("sheets.write", lambda p: (drive.sheet_write(_str(p, "id"), _str(p, "range"), p.get("values")), {})[1])
    reg("webapps.list", lambda p: [wa_item(a) for a in webapps.list()])
    reg("webapps.add", lambda p: wa_item(webapps.add(_str(p, "name"), _str(p, "url"))))
    reg("webapps.remove", wa_remove)
    reg("webapps.show", wa_show)
    reg("webapps.hide", lambda p: (need_host().hide_all(), {})[1])
    reg("webapps.nav", wa_nav)
    reg("webapps.go", lambda p: {"result": need_host().go(_str(p, "id"), _str(p, "text"))})
    reg("webapps.info", lambda p: need_host().info(_str(p, "id")))
    reg("webapps.close", lambda p: (need_host().close_app(_str(p, "id")), {})[1])
    reg("webapps.browser", lambda p: {"ok": need_host().open_in_browser(_str(p, "id"))})

    d.art = library.art_for           # the shell serves song thumbnails at nova://art/<id>
    d.library = library
    return d
