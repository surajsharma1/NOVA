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
    from core.db import Database
    from core.kwin import Stealth
    from core.meeting import MeetingService
    from core.recorder import Recorder
    from core.recording import RecordingStore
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
    recorder = Recorder(RecordingStore(db))
    use_tray = tray.available()
    def restart():
        """Start a fresh NOVA a moment after this one quits (the single-instance guard needs us gone first)."""
        import subprocess
        from PySide6.QtCore import QMetaObject
        subprocess.Popen(["/bin/sh", "-c", 'sleep 2; exec "$0"', launcher], start_new_session=True,
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        QMetaObject.invokeMethod(app, "quit", Qt.ConnectionType.QueuedConnection)   # thread-safe

    from core.db import default_path
    from core.fs_browse import FolderBrowser
    from core.library import MusicLibrary
    from core.localplayer import LocalPlayer
    library = MusicLibrary(Settings(db), FolderBrowser(), index_path=default_path().parent / "music_index.json")
    player = LocalPlayer(library)
    api = build_dispatcher(db, launcher, recorder=recorder, meeting=meeting, stealth=stealth, restart=restart,
                           library=library, local_player=player)
    library.start()        # look through the saved music folders in the background
    window = shell.MainWindow(Bridge(api), WEB_OUT, use_tray=use_tray, art=api.art)
    quick = pill.Pill(api, recorder.state)
    app.setQuitOnLastWindowClosed(not use_tray)
    shots = ShotWatch()
    shots.started.connect(lambda _name: quick.hide_for_capture())
    keep = [shots, instance.listen({"show": window.show_window, "note": quick.begin_note}), quick]
    if use_tray:
        keep.append(tray.Tray(window))
    if "--quick-note" in sys.argv:
        quick.begin_note()
    elif not (use_tray and "--tray" in sys.argv):
        window.show()
    app.aboutToQuit.connect(recorder.shutdown)   # finalize an active recording before exiting
    app.aboutToQuit.connect(window.shutdown)
    app.aboutToQuit.connect(stealth.disable)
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
