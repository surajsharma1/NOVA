"""NOVA entry point. Default UI: Next.js in a native WebEngine shell. `--qml` runs the legacy QML UI."""
import logging
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
WEB_OUT = ROOT / "web" / "out"


def run_web() -> int:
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
    if instance.send("note" if "--quick-note" in sys.argv else "show"):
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
            window.view.page().runJavaScript(f"window.__novaGo && window.__novaGo('/webapps/?open={app_id}')")
    webapp_host.open_requested.connect(go_to_webapps)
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
        from core.secrets import SecretStore
        assistant = AssistantService(window, answerer=Answerer.from_settings(settings, SecretStore()), webapps=webapps, webapp_host=webapp_host)      # "Hey Nova" wakes it; "open Nova" brings this window up
        if settings.get_bool("assistant"):
            assistant.start()
        app.aboutToQuit.connect(assistant.stop)
    def set_listening(on: bool) -> None:
        settings.set("assistant", "1" if on else "0")
        assistant.set_listening(on)
    keep = [shots, instance.listen({"show": window.show_window, "note": quick.begin_note}), quick]
    if assistant:
        keep.append(assistant)
    if use_tray:
        keep.append(tray.Tray(window, listening=(settings.get_bool("assistant"), set_listening) if assistant else None))
    if "--quick-note" in sys.argv:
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


def run_qml() -> int:
    os.environ.setdefault("QT_QUICK_CONTROLS_STYLE", "Basic")
    from PySide6.QtCore import QUrl
    from PySide6.QtQml import QQmlApplicationEngine
    from PySide6.QtWidgets import QApplication
    from core.db import Database
    from core.notes import NoteStore, NotesModel
    from core.settings import Settings

    app = QApplication(sys.argv)
    app.setApplicationName("NOVA")
    app.setDesktopFileName("nova")
    db = Database()
    engine = QQmlApplicationEngine()
    engine.warnings.connect(lambda ws: [print("QML:", w.toString(), file=sys.stderr) for w in ws])
    ctx = engine.rootContext()
    ctx.setContextProperty("notesModel", NotesModel(NoteStore(db)))
    ctx.setContextProperty("settingsStore", Settings(db))
    engine.load(QUrl.fromLocalFile(str(ROOT / "ui" / "Main.qml")))
    if not engine.rootObjects():
        return 1
    code = app.exec()
    db.close()
    return code


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    sys.exit(run_qml() if "--qml" in sys.argv else run_web())
