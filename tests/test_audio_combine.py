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


def test_all_outputs_combines_every_physical_sink_and_moves_streams():
    from core.audio_combine import physical_sinks
    listing = TWO + f"600\t{COMBINED_SINK}\tPipeWire\ts16le 2ch 48000Hz\tIDLE\n61\tnova_echo_sink\tPipeWire\tx\tIDLE\n"
    assert physical_sinks(listing) == ["alsa_output.pci.analog-stereo", "bluez_output.29_AF.1", "bluez_output.AA_BB.1"]
    calls = []

    def run(argv, **_):
        calls.append(argv)
        out = {"load-module": "77\n", "get-default-sink": "alsa_output.pci.analog-stereo\n",
               "sinks": listing, "sink-inputs": "9\t54\t-\tPipeWire\tx\n"}
        key = next((k for k in out if k in argv), None)
        return SimpleNamespace(returncode=0, stdout=out.get(key, ""))
    c = CombinedOutput(run)
    assert c.sync(all_outputs=True) == COMBINED_SINK
    assert ["pactl", "move-sink-input", "9", COMBINED_SINK] in calls
    assert ["pactl", "set-default-sink", COMBINED_SINK] in calls
    c.close()
    assert ["pactl", "set-default-sink", "alsa_output.pci.analog-stereo"] in calls
