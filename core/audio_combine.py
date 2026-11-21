"""Play to every connected Bluetooth speaker/headset at once.

Linux lets several Bluetooth audio devices be connected together, but an app only sends sound to one output. When two or more
Bluetooth sinks are present this loads PulseAudio/PipeWire's `module-combine-sink` over them and exposes one virtual sink
(COMBINED_SINK) that the player targets; with fewer than two it removes that sink again. All commands are fixed argv lists and the
only value passed in is a sink name that pactl itself reported."""
import atexit
import re
import subprocess

COMBINED_SINK = "nova_combined"
BLUETOOTH_PREFIXES = ("bluez_output.", "bluez_sink.")
PACTL_TIMEOUT_S = 3
_SAFE_NAME = re.compile(r"^[A-Za-z0-9_.:\-]+$")


def bluetooth_sinks(short_listing: str) -> list:
    """Names of the Bluetooth sinks in `pactl list short sinks` output (sorted, so the same set always gives the same list)."""
    names = {cols[1] for cols in (line.split("\t") for line in short_listing.splitlines()) if len(cols) > 1}
    return sorted(n for n in names if n.startswith(BLUETOOTH_PREFIXES) and _SAFE_NAME.match(n))


class CombinedOutput:
    def __init__(self, run=subprocess.run):
        self._run = run
        self._module = None            # id of the module-combine-sink we loaded
        self._slaves: list = []
        atexit.register(self.close)

    def _pactl(self, *args):
        try:
            r = self._run(["pactl", *args], capture_output=True, text=True, timeout=PACTL_TIMEOUT_S)
        except (OSError, subprocess.TimeoutExpired):
            return None
        return r.stdout.strip() if r.returncode == 0 else None

    def sync(self):
        """Make the combined sink match the connected Bluetooth devices. Returns its name, or None when fewer than two are connected."""
        listing = self._pactl("list", "short", "sinks")
        if listing is None:
            return None
        slaves = bluetooth_sinks(listing)
        if len(slaves) < 2:
            self.close()
            return None
        if self._module is not None and slaves == self._slaves and COMBINED_SINK in listing:
            return COMBINED_SINK
        self.close()
        module = self._pactl("load-module", "module-combine-sink", f"sink_name={COMBINED_SINK}",
                             "sink_properties=device.description=NOVA-all-Bluetooth", f"slaves={','.join(slaves)}")
        if module is None or not module.isdigit():
            return None
        self._module, self._slaves = module, slaves
        return COMBINED_SINK

    def close(self) -> None:
        if self._module is not None:
            self._pactl("unload-module", self._module)
        self._module, self._slaves = None, []
