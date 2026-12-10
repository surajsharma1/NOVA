"""Nova's hands on the user's phone, through KDE Connect (the `kdeconnect-cli` that ships with it): which phone is paired and reachable, its battery,
ringing it to find it, sending it text or a file, and an SMS from it. Nothing is installed or paired here: that is KDE Connect's own job."""
from __future__ import annotations

import re
import shutil
import subprocess
from dataclasses import dataclass

TIMEOUT_S = 15
_DEVICE = re.compile(r"^- (?P<name>.*?): (?P<id>[0-9a-f]{8,}) .*?\((?P<state>[^)]*)\)\s*$")
_NUMBER = re.compile(r"^\+?[0-9][0-9 \-]{5,18}$")


@dataclass(frozen=True)
class Phone:
    id: str
    name: str


class PhoneError(Exception):
    """Plain-language reason, safe to say aloud."""


class Phones:
    def __init__(self, run=subprocess.run, which=shutil.which):
        self._run, self._which = run, which

    def _cli(self, *args: str) -> str:
        if not self._which("kdeconnect-cli"):
            raise PhoneError("KDE Connect is not installed")
        try:
            done = self._run(["kdeconnect-cli", *args], capture_output=True, text=True, timeout=TIMEOUT_S)
        except (OSError, subprocess.SubprocessError):
            raise PhoneError("KDE Connect did not answer") from None
        if done.returncode != 0:
            raise PhoneError((done.stderr or done.stdout or "KDE Connect refused that").strip().splitlines()[-1][:120])
        return done.stdout

    def reachable(self) -> list[Phone]:
        """Paired phones that can be reached right now."""
        phones = []
        for line in self._cli("--list-devices").splitlines():
            m = _DEVICE.match(line.strip())
            if m and "paired" in m["state"] and "reachable" in m["state"] and "not reachable" not in m["state"]:
                phones.append(Phone(m["id"], m["name"]))
        return phones

    def _one(self) -> Phone:
        phones = self.reachable()
        if not phones:
            raise PhoneError("I can't reach your phone: open KDE Connect on it and make sure it is on the same Wi-Fi")
        return phones[0]

    def battery(self, phone: Phone) -> str:
        """"57 percent, charging" (empty when the phone does not share its battery)."""
        try:
            out = self._run(["qdbus6", "org.kde.kdeconnect", f"/modules/kdeconnect/devices/{phone.id}/battery", "org.kde.kdeconnect.device.battery.charge"],
                            capture_output=True, text=True, timeout=TIMEOUT_S)
            charge = int(out.stdout.strip())
            charging = self._run(["qdbus6", "org.kde.kdeconnect", f"/modules/kdeconnect/devices/{phone.id}/battery", "org.kde.kdeconnect.device.battery.isCharging"],
                                 capture_output=True, text=True, timeout=TIMEOUT_S).stdout.strip() == "true"
        except (OSError, subprocess.SubprocessError, ValueError):
            return ""
        return f"{charge} percent{', charging' if charging else ''}" if charge >= 0 else ""

    def status(self) -> str:
        phone = self._one()
        battery = self.battery(phone)
        return f"{phone.name} is connected" + (f", battery {battery}" if battery else "")

    def ring(self) -> str:
        phone = self._one()
        self._cli("--device", phone.id, "--ring")
        return f"Ringing {phone.name}"

    def send_text(self, text: str) -> str:
        phone = self._one()
        self._cli("--device", phone.id, "--share-text", text)
        return f"Sent that to {phone.name}"

    def send_file(self, path: str) -> str:
        phone = self._one()
        self._cli("--device", phone.id, "--share", path)
        return f"Sending the file to {phone.name}"

    def sms(self, to: str, message: str) -> str:
        if not _NUMBER.match(to.strip()):
            raise PhoneError("I need a phone number to text, not a name")
        phone = self._one()
        self._cli("--device", phone.id, "--send-sms", message, "--destination", to.strip())
        return f"Text sent to {to.strip()}"
