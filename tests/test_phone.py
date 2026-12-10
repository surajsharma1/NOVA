from types import SimpleNamespace

import pytest

from assistant.phone import PhoneError, Phones
from assistant.tools import TOOLS, Toolbox

LIST = """- V2036: 4110f5b5a76941cabdf79a5ab45a53bc on 192.168.1.37 via LAN (paired and reachable)
- laptop: 7950d23e9bee46b080cfaefea732d26c on 192.168.1.82 via LAN (reachable)
- old: 1234567890abcdef1234567890abcdef (paired)
3 devices found
"""


class Cli:
    def __init__(self, listing=LIST, fail=False):
        self.calls, self.listing, self.fail = [], listing, fail

    def __call__(self, argv, **kw):
        self.calls.append(argv)
        if argv[0] == "qdbus6":
            return SimpleNamespace(returncode=0, stdout="57\n" if argv[-1].endswith("charge") else "true\n", stderr="")
        if self.fail:
            return SimpleNamespace(returncode=1, stdout="", stderr="no such device")
        return SimpleNamespace(returncode=0, stdout=self.listing if "--list-devices" in argv else "", stderr="")


def phones(cli=None):
    return Phones(run=cli or Cli(), which=lambda n: f"/usr/bin/{n}")


def test_only_a_paired_and_reachable_phone_counts():
    assert [p.name for p in phones().reachable()] == ["V2036"]


def test_status_includes_the_battery():
    assert phones().status() == "V2036 is connected, battery 57 percent, charging"


def test_ring_and_share_use_the_cli_with_the_device_id():
    cli = Cli()
    p = phones(cli)
    assert p.ring() == "Ringing V2036" and p.send_text("hello") == "Sent that to V2036"
    assert ["kdeconnect-cli", "--device", "4110f5b5a76941cabdf79a5ab45a53bc", "--share-text", "hello"] in cli.calls


def test_no_phone_gives_a_plain_reason():
    with pytest.raises(PhoneError, match="can't reach your phone"):
        phones(Cli(listing="0 devices found\n")).ring()
    with pytest.raises(PhoneError, match="not installed"):
        Phones(which=lambda n: None).status()


def test_sms_needs_a_number_not_a_name():
    with pytest.raises(PhoneError, match="phone number"):
        phones().sms("mom", "hi")
    cli = Cli()
    phones(cli).sms("+91 98765 43210", "on my way")
    assert ["kdeconnect-cli", "--device", "4110f5b5a76941cabdf79a5ab45a53bc", "--send-sms", "on my way", "--destination", "+91 98765 43210"] in cli.calls


def test_toolbox_phone_tools_and_risk(tmp_path):
    assert {t.name: t.risk for t in TOOLS if t.name.startswith("phone_")} == {
        "phone_status": "read", "phone_ring": "act", "phone_send_text": "act", "phone_send_file": "act", "phone_sms": "confirm"}
    (tmp_path / "a.txt").write_text("x")
    (tmp_path / ".env").write_text("SECRET=1")
    tb = Toolbox(SimpleNamespace(), home=tmp_path, phones=phones())
    assert tb.call("phone_status", {}).ok
    assert tb.call("phone_send_file", {"path": str(tmp_path / "a.txt")}).ok
    assert not tb.call("phone_send_file", {"path": str(tmp_path / ".env")}).ok
