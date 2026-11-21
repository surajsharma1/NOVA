from types import SimpleNamespace

from core.audio_combine import COMBINED_SINK, CombinedOutput, bluetooth_sinks

TWO = ("54\talsa_output.pci.analog-stereo\tPipeWire\ts32le 2ch 48000Hz\tSUSPENDED\n"
       "485\tbluez_output.29_AF.1\tPipeWire\ts16le 1ch 16000Hz\tRUNNING\n"
       "490\tbluez_output.AA_BB.1\tPipeWire\ts16le 2ch 48000Hz\tIDLE\n")
ONE = TWO.split("\n")[0] + "\n" + TWO.split("\n")[1] + "\n"


def fake_run(listing, calls):
    def run(argv, **_):
        calls.append(argv)
        out = "77\n" if "load-module" in argv else (listing["v"] if "list" in argv else "")
        return SimpleNamespace(returncode=0, stdout=out)
    return run


def test_bluetooth_sinks_ignores_other_outputs():
    assert bluetooth_sinks(TWO) == ["bluez_output.29_AF.1", "bluez_output.AA_BB.1"]


def test_two_devices_load_combined_sink_once():
    calls, listing = [], {"v": TWO}
    c = CombinedOutput(fake_run(listing, calls))
    assert c.sync() == COMBINED_SINK
    listing["v"] = TWO + f"600\t{COMBINED_SINK}\tPipeWire\ts16le 2ch 48000Hz\tIDLE\n"
    assert c.sync() == COMBINED_SINK
    assert sum("load-module" in a for a in calls) == 1
    assert "slaves=bluez_output.29_AF.1,bluez_output.AA_BB.1" in next(a for a in calls if "load-module" in a)


def test_dropping_to_one_device_unloads_combined_sink():
    calls, listing = [], {"v": TWO}
    c = CombinedOutput(fake_run(listing, calls))
    c.sync()
    listing["v"] = ONE
    assert c.sync() is None
    assert ["pactl", "unload-module", "77"] in calls
