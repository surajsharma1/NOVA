"""Bluetooth side of the music player: which audio devices are connected, and the BlueZ `mpris-proxy` link.

The buttons of a headset reach NOVA through KDE's media keys (see core/mpris.py). `mpris-proxy` (part of BlueZ) additionally
shows NOVA's song and progress on the device and lets it control volume/position, so Settings can switch it on for the user.
Everything runs as the user with fixed commands; nothing from the UI ends up in a command line."""
import json
import shutil
import subprocess

PROXY_UNIT = "mpris-proxy.service"
# Bluetooth audio profiles: A2DP sink, headset, hands-free, remote control (AVRCP controller/target)
STATUS_TIMEOUT_S, CHANGE_TIMEOUT_S = 3, 20   # reading status must stay quick; switching a service on may take longer
AUDIO_UUIDS = {"0000110b", "00001108", "0000111e", "0000110e", "0000110c"}


class BluetoothError(ValueError):
    """Message is safe to show to the user."""


class Bluetooth:
    def __init__(self, mpris=None, run=subprocess.run):
        self._mpris, self._run = mpris, run

    def _call(self, argv: list, timeout=STATUS_TIMEOUT_S):
        try:
            return self._run(argv, capture_output=True, text=True, timeout=timeout)
        except (OSError, subprocess.TimeoutExpired):
            return None

    def devices(self) -> list:
        """Connected Bluetooth audio devices: [{name, icon}]."""
        r = self._call(["busctl", "--system", "--json=short", "call", "org.bluez", "/", "org.freedesktop.DBus.ObjectManager", "GetManagedObjects"])
        if r is None or r.returncode != 0:
            return []
        try:
            objects = json.loads(r.stdout)["data"][0]
        except (ValueError, KeyError, IndexError):
            return []
        out = []
        for ifaces in objects.values():
            dev = {k: v.get("data") for k, v in ifaces.get("org.bluez.Device1", {}).items()}
            uuids = {u[:8] for u in dev.get("UUIDs", [])}
            if dev.get("Connected") and uuids & AUDIO_UUIDS:
                out.append({"name": dev.get("Alias") or dev.get("Name") or "Bluetooth device", "icon": dev.get("Icon", "")})
        return sorted(out, key=lambda d: d["name"].lower())

    def _systemctl(self, *args, timeout=STATUS_TIMEOUT_S):
        return self._call(["systemctl", "--user", *args, PROXY_UNIT], timeout)

    def proxy(self) -> dict:
        active, enabled = self._systemctl("is-active"), self._systemctl("is-enabled")
        return {"available": shutil.which("mpris-proxy") is not None,
                "active": bool(active and active.stdout.strip() == "active"),
                "enabled": bool(enabled and enabled.stdout.strip() == "enabled")}

    def status(self) -> dict:
        return {"player": bool(self._mpris and self._mpris.running), "devices": self.devices(), "proxy": self.proxy()}

    def set_proxy(self, on: bool) -> dict:
        if on and shutil.which("mpris-proxy") is None:
            raise BluetoothError("mpris-proxy is not installed. It comes with BlueZ (the bluez package).")
        r = self._systemctl("enable" if on else "disable", "--now", timeout=CHANGE_TIMEOUT_S)
        if r is None or r.returncode != 0:
            raise BluetoothError("Could not change the Bluetooth media link. " + ((r.stderr.strip()[-160:]) if r else "systemctl is unavailable."))
        return self.status()
