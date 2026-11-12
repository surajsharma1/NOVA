import socket

import pytest

from core import system
from core.system import CommandError, safe_argv


def test_safe_argv_parses_quotes():
    assert safe_argv('npm run "dev server"') == ["npm", "run", "dev server"]
    assert safe_argv(["ls", "-la"]) == ["ls", "-la"]


@pytest.mark.parametrize("cmd", ["sudo ls", "/usr/bin/sudo ls", "env sudo ls", "bash -c 'sudo rm x'",
                                 "pkexec x", "doas x", "", "   ", "echo 'unterminated"])
def test_unsafe_or_bad_commands_rejected(cmd):
    with pytest.raises(CommandError):
        safe_argv(cmd)


def test_port_in_use_detects_listener():
    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen()
    port = srv.getsockname()[1]
    assert system.port_in_use(port) is True
    srv.close()
    assert system.port_in_use(port) is False


def test_valid_port():
    assert system.valid_port(3000) and not system.valid_port(0) and not system.valid_port(70000)
    assert not system.valid_port(True) and not system.valid_port("80")


def test_spawn_missing_command():
    with pytest.raises(CommandError, match="not found"):
        system.spawn(["definitely-not-a-real-binary-xyz"])
