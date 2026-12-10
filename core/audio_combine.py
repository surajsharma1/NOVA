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


def physical_sinks(short_listing: str) -> list:
    """Every real output (built-in speakers, USB, Bluetooth, HDMI...), leaving out NOVA's own virtual sinks."""
    names = {cols[1] for cols in (line.split("\t") for line in short_listing.splitlines()) if len(cols) > 1}
    return sorted(n for n in names if not n.startswith("nova_") and _SAFE_NAME.match(n))


def sink_input_ids(short_listing: str) -> list:
    """(stream id, sink id) pairs from `pactl list short sink-inputs`."""
    rows = (line.split("\t") for line in short_listing.splitlines())
    return [(c[0], c[1]) for c in rows if len(c) > 1 and c[0].isdigit() and c[1].isdigit()]


class CombinedOutput:
    def __init__(self, run=subprocess.run):
        self._run = run
        self._module = None            # id of the module-combine-sink we loaded
        self._slaves: list = []
        self._previous_default = None  # default sink before "all outputs" took over, restored when it is turned off
        atexit.register(self.close)

    def _pactl(self, *args):
        try:
            r = self._run(["pactl", *args], capture_output=True, text=True, timeout=PACTL_TIMEOUT_S)
        except (OSError, subprocess.TimeoutExpired):
            return None
        return r.stdout.strip() if r.returncode == 0 else None

    def sync(self, all_outputs: bool = False):
        """Make the combined sink match the connected devices: every output when `all_outputs`, else just the Bluetooth ones.
        Returns its name, or None when fewer than two are connected."""
        listing = self._pactl("list", "short", "sinks")
        if listing is None:
            return None
        slaves = (physical_sinks if all_outputs else bluetooth_sinks)(listing)
        if len(slaves) < 2:
            self.close()
            return None
        if self._module is not None and slaves == self._slaves and COMBINED_SINK in listing:
            if all_outputs:
                self._take_over()
            return COMBINED_SINK
        self.close()
        module = self._pactl("load-module", "module-combine-sink", f"sink_name={COMBINED_SINK}",
                             "sink_properties=device.description=NOVA-all-Bluetooth", f"slaves={','.join(slaves)}")
        if module is None or not module.isdigit():
            return None
        self._module, self._slaves = module, slaves
        if all_outputs:
            self._take_over()
        return COMBINED_SINK

    def _take_over(self) -> None:
        """Make the combined sink the default and move every app that is already playing onto it (Chrome, Spotify, ...)."""
        current = self._pactl("get-default-sink")
        if current and current != COMBINED_SINK:
            self._previous_default = current
            self._pactl("set-default-sink", COMBINED_SINK)
        sinks = self._pactl("list", "short", "sinks") or ""
        combined_id = next((c[0] for c in (l.split("\t") for l in sinks.splitlines()) if len(c) > 1 and c[1] == COMBINED_SINK), None)
        if combined_id is None:
            return
        for stream, sink in sink_input_ids(self._pactl("list", "short", "sink-inputs") or ""):
            if sink != combined_id:
                self._pactl("move-sink-input", stream, COMBINED_SINK)

    def close(self) -> None:
        if self._previous_default and self._module is not None and _SAFE_NAME.match(self._previous_default):
            self._pactl("set-default-sink", self._previous_default)
        self._previous_default = None
        if self._module is not None:
            self._pactl("unload-module", self._module)
        self._module, self._slaves = None, []
