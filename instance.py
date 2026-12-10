"""Single-instance guard: a second launch forwards a command ("show" / "note" / "wake") to the running one."""
import os

from PySide6.QtNetwork import QLocalServer, QLocalSocket

NAME = f"nova-{os.getuid()}"


def send(command: str, name: str = NAME) -> bool:
    """If another NOVA is up, hand it `command` and return True."""
    s = QLocalSocket()
    s.connectToServer(name)
    if s.waitForConnected(300):
        s.write(command.encode())
        s.waitForBytesWritten(300)
        s.disconnectFromServer()
        return True
    return False


def listen(handlers: dict, name: str = NAME) -> QLocalServer:
    """handlers: {"show": fn, "note": fn, "wake": fn}. Unknown commands are ignored."""
    QLocalServer.removeServer(name)  # clear a stale socket from a crash
    server = QLocalServer()
    server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)  # only this user

    def on_connection():
        sock = server.nextPendingConnection()

        def read():
            cmd = bytes(sock.readAll()).decode(errors="ignore").strip()
            if cmd in handlers:
                handlers[cmd]()
            sock.disconnectFromServer()
        sock.readyRead.connect(read)
        sock.disconnected.connect(sock.deleteLater)
    server.newConnection.connect(on_connection)
    server.listen(name)
    return server
