import json
from types import SimpleNamespace as R

import pytest

from core import bluetooth
from core.bluetooth import Bluetooth, BluetoothError


def device(alias, connected, uuid="0000110b-0000-1000-8000-00805f9b34fb", icon="audio-headset"):
    return {"org.bluez.Device1": {"Alias": {"type": "s", "data": alias}, "Connected": {"type": "b", "data": connected},
                                  "UUIDs": {"type": "as", "data": [uuid]}, "Icon": {"type": "s", "data": icon}}}


def managed(*devs):
    objs = {f"/org/bluez/hci0/dev_{i}": d for i, d in enumerate(devs)}
    objs["/org/bluez/hci0"] = {"org.bluez.Adapter1": {}}
    return json.dumps({"type": "a{oa{sa{sv}}}", "data": [objs]})


def runner(out=None, rc=0, units=("inactive", "disabled")):
    calls = []

    def run(argv, **kw):
        calls.append(argv)
        if argv[0] == "busctl":
            return R(returncode=rc, stdout=out or "", stderr="")
        verb = argv[2]
        text = {"is-active": units[0], "is-enabled": units[1]}.get(verb, "")
        return R(returncode=rc if verb in ("enable", "disable") else 0, stdout=text, stderr="boom")
    run.calls = calls
    return run


def test_only_connected_audio_devices_are_listed_sorted():
    out = managed(device("Zed Buds", True), device("Alpha", True), device("Off", False), device("Keyboard", True, "00001124-0000"))
    assert [d["name"] for d in Bluetooth(run=runner(out)).devices()] == ["Alpha", "Zed Buds"]


@pytest.mark.parametrize("out,rc", [("not json", 0), ("", 1), (json.dumps({"data": []}), 0)])
def test_unreadable_bluez_means_no_devices(out, rc):
    assert Bluetooth(run=runner(out, rc)).devices() == []


def test_status_reports_player_devices_and_proxy(monkeypatch):
    monkeypatch.setattr(bluetooth.shutil, "which", lambda n: "/usr/bin/mpris-proxy")
    st = Bluetooth(R(running=True), run=runner(managed(device("Buds", True)), units=("active", "enabled"))).status()
    assert st["player"] and st["devices"][0]["name"] == "Buds" and st["proxy"] == {"available": True, "active": True, "enabled": True}
    assert Bluetooth(run=runner()).status()["player"] is False


def test_proxy_toggle_uses_fixed_commands(monkeypatch):
    monkeypatch.setattr(bluetooth.shutil, "which", lambda n: "/usr/bin/mpris-proxy")
    run = runner()
    bt = Bluetooth(run=run)
    bt.set_proxy(True)
    bt.set_proxy(False)
    assert ["systemctl", "--user", "enable", "--now", "mpris-proxy.service"] in run.calls
    assert ["systemctl", "--user", "disable", "--now", "mpris-proxy.service"] in run.calls


def test_proxy_errors_are_friendly(monkeypatch):
    monkeypatch.setattr(bluetooth.shutil, "which", lambda n: None)
    with pytest.raises(BluetoothError, match="not installed"):
        Bluetooth(run=runner()).set_proxy(True)
    monkeypatch.setattr(bluetooth.shutil, "which", lambda n: "/usr/bin/mpris-proxy")
    with pytest.raises(BluetoothError, match="Could not change"):
        Bluetooth(run=runner(rc=1)).set_proxy(True)

    def boom(*a, **k):
        raise FileNotFoundError()
    with pytest.raises(BluetoothError):
        Bluetooth(run=boom).set_proxy(False)
