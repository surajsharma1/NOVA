"""Safe process/port helpers. Never uses a shell; refuses privilege escalation."""
import os
import shlex
import socket
import subprocess

FORBIDDEN = {"sudo", "su", "pkexec", "doas", "gksu", "gksudo", "kdesu"}


class CommandError(ValueError):
    """Message is safe to show to the user."""


def safe_argv(cmd) -> list:
    """Parse a command string (or list) into argv. Best-effort block on sudo-style tools."""
    try:
        argv = shlex.split(cmd) if isinstance(cmd, str) else list(cmd)
    except ValueError as e:
        raise CommandError(f"Invalid command syntax: {e}")
    if not argv or not all(isinstance(a, str) and a for a in argv):
        raise CommandError("Command is empty")
    for arg in argv:
        for tok in (arg, *arg.split()):
            if os.path.basename(tok) in FORBIDDEN:
                raise CommandError("Commands that escalate privileges (sudo, su, ...) are not allowed")
    return argv


def valid_port(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool) and 1 <= v <= 65535


def port_in_use(port: int, host: str = "127.0.0.1", timeout: float = 0.3) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(timeout)
        return s.connect_ex((host, port)) == 0


def spawn(argv: list, cwd=None) -> None:
    """Start a detached process (editor, terminal, xdg-open); does not wait."""
    try:
        subprocess.Popen(argv, cwd=cwd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, start_new_session=True)
    except FileNotFoundError:
        raise CommandError(f"Command not found: {argv[0]}")
    except (PermissionError, NotADirectoryError) as e:
        raise CommandError(f"Could not start {argv[0]}: {e.strerror or e}")


def open_path(target: str) -> None:
    spawn(["xdg-open", target])
