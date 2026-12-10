"""NOVA entry point. Default UI: Next.js in a native WebEngine shell."""
import logging
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
WEB_OUT = ROOT / "web" / "out"


def run_web() -> int:
    from core.memory import tune_malloc
    tune_malloc()                                   # before any thread or model exists: freed model memory must go back to the system
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication, QMessageBox
    import instance
    import pill
    from core.shotwatch import ShotWatch
    import tray
    import webshell as shell
    from core.api import build_dispatcher
    from core.bridge import Bridge
    from core.db import Database, default_path
    from core.kwin import Stealth
    from core.meeting import MeetingService
    from core.recorder import Recorder
    from core.recording import RecordingStore, ScreenMemory
    from core.settings import Settings

    shell.register_scheme()
    app = QApplication(sys.argv)
    app.setApplicationName("NOVA")
    app.setDesktopFileName("nova")
    app.setWindowIcon(tray.app_icon())
    if instance.send("note" if "--quick-note" in sys.argv else "wake" if "--wake" in sys.argv else "show"):
        return 0  # already running: it was told what to do
    if not shell.dev_url() and not (WEB_OUT / "index.html").is_file():
        QMessageBox.critical(None, "NOVA", "UI not built. Run ./start.sh (it builds web/ first).")
        return 1

    db = Database()
    launcher = os.environ.get("NOVA_LAUNCHER") or str(ROOT / "start.sh")
    meeting = MeetingService(db)
    stealth = Stealth()
    if Settings(db).get("stealth") != "0":
        stealth.enable()  # hide NOVA's windows from capture/sharing, pin the pill on top (before windows exist)
    recorder = Recorder(RecordingStore(db), memory=ScreenMemory(default_path().parent / "screen_token"))
    use_tray = tray.available()
    def restart():
        """Start a fresh NOVA a moment after this one quits (the single-instance guard needs us gone first)."""
        import subprocess
        from PySide6.QtCore import QMetaObject
        subprocess.Popen(["/bin/sh", "-c", 'sleep 2; exec "$0"', launcher], start_new_session=True,
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        QMetaObject.invokeMethod(app, "quit", Qt.ConnectionType.QueuedConnection)   # thread-safe

    from core.fs_browse import FolderBrowser
    from core.library import MusicLibrary
    from core.localplayer import LocalPlayer
    from core.mpris import MprisServer
    from core.bluetooth import Bluetooth
    library = MusicLibrary(Settings(db), FolderBrowser(), index_path=default_path().parent / "music_index.json")
    player = LocalPlayer(library)
    mpris = MprisServer(player, library)
    mpris.start()          # media keys and Bluetooth headset buttons can now reach the player
    from core.webapps import WebAppStore
    from core.webapps_view import WebAppHost
    webapps = WebAppStore(Settings(db))
    webapp_host = WebAppHost(webapps, default_path().parent)      # websites as apps inside NOVA (the Web Apps page)
    api = build_dispatcher(db, launcher, recorder=recorder, meeting=meeting, stealth=stealth, restart=restart,
                           library=library, local_player=player, bluetooth=Bluetooth(mpris), webapps_host=webapp_host)
    library.start()        # look through the saved music folders in the background
    window = shell.MainWindow(Bridge(api), WEB_OUT, use_tray=use_tray, art=api.art)
    webapp_host.attach(window)
    window.webapp_host = webapp_host

    def go_to_webapps(app_id: str, _url: str) -> None:
        """A voice command (or anything else) asked for a web app: bring NOVA forward on the Web Apps page with that app open."""
        import re as _re
        window.show_window()
        if _re.fullmatch(r"[a-z0-9-]{1,40}", app_id):
            window.run_js(f"window.__novaGo && window.__novaGo('/webapps/?open={app_id}')")
    webapp_host.open_requested.connect(go_to_webapps)

    from PySide6.QtCore import QObject, Signal, Slot

    class Navigator(QObject):
        """"Open the notes section": the voice thread asks, the window changes page on the GUI thread (a queued signal)."""
        go = Signal(str)

        def __init__(self):
            super().__init__()
            self.go.connect(self._go)

        @Slot(str)
        def _go(self, path: str) -> None:
            import json as _json
            window.show_window()
            window.run_js(f"window.__novaGo && window.__novaGo({_json.dumps(path)})")

        def navigate(self, path: str) -> bool:
            import re as _re
            if not _re.fullmatch(r"/(?:[a-z]{1,20}/)?", path):
                return False
            self.go.emit(path)
            return True

    navigator = Navigator()
    app.aboutToQuit.connect(webapp_host.shutdown)
    quick = pill.Pill(api, recorder.state)
    import threading
    from core.kwin import activate_main_window
    # Wayland only lets an app *ask* to be raised; under a tiling window manager (e.g. Karousel) the window would stay off-screen.
    window.on_shown = lambda: threading.Thread(target=activate_main_window, daemon=True, name="nova-activate").start()
    app.setQuitOnLastWindowClosed(not use_tray)
    shots = ShotWatch()
    shots.started.connect(lambda _name: quick.hide_for_capture())
    settings = Settings(db)
    assistant = None
    if "--no-assistant" not in sys.argv:
        from assistant.service import AssistantService
        from assistant.llm import Answerer
        from assistant.services import make_sections
        from core.secrets import SecretStore
        assistant = AssistantService(window, answerer=Answerer.from_settings(settings, SecretStore()), webapps=webapps, webapp_host=webapp_host,
                                     always=settings.get_bool("listen_always"),      # on demand by default (shortcut / tray); "Hey Nova" only when "Always listen" is on
                                     sections=make_sections(api, navigator.navigate))      # NOVA's own pages as assistant tools (the same handlers the pages call)
        if assistant.always:
            assistant.start()
        app.aboutToQuit.connect(assistant.stop)
    from core.assistant_chat import AssistantChat, register as register_chat
    register_chat(api, AssistantChat(assistant.brain if assistant else None))      # the Assistant page types into the same brain the voice uses
    def preview_voice(p):
        """Settings -> Voice: hear a voice before (or after) choosing it. It uses the shared speaker, so it is the very voice she will have."""
        from assistant.app import shared_speaker
        from core.bridge import ApiError
        from core.voice import start_preview
        if assistant is None:
            raise ApiError("The assistant is turned off, so there is no voice to preview.")
        assistant.note_activity()
        start_preview(shared_speaker(), p.get("id"), done=assistant.note_activity)
        return {}
    api.register("voice.preview", preview_voice)
    def set_always(on: bool) -> None:
        settings.set("listen_always", "1" if on else "0")
        assistant.set_always(on)
    wake = assistant.wake if assistant else window.show_window        # the keyboard shortcut: "listen to me now", no "Hey Nova" needed
    keep = [shots, instance.listen({"show": window.show_window, "note": quick.begin_note, "wake": wake}), quick]
    if assistant:
        keep.append(assistant)
    if use_tray:
        keep.append(tray.Tray(window, listening=(assistant.always, set_always, assistant.wake) if assistant else None))
    if "--wake" in sys.argv and assistant:
        assistant.wake()
    elif "--quick-note" in sys.argv:
        quick.begin_note()
    elif not (use_tray and "--tray" in sys.argv):
        window.show_window()   # not plain show(): also asks the compositor to bring it into view
    app.aboutToQuit.connect(recorder.shutdown)   # finalize an active recording before exiting
    app.aboutToQuit.connect(window.shutdown)
    app.aboutToQuit.connect(stealth.disable)
    app.aboutToQuit.connect(mpris.stop)
    app.aboutToQuit.connect(api.vaults.close)   # built-in vaults: save edits from other apps, remove temporary copies
    code = app.exec()
    db.close()
    return code


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    sys.exit(run_web())
