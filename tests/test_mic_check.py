"""The microphone test: what a recording says about the mic (too hot, too quiet, noisy, fine) and the plain-language advice."""
import pytest

from assistant.mic import CLEAN_MIC, judge, parse_astats

ASTATS = """[Parsed_astats_0 @ 0x1] Overall
[Parsed_astats_0 @ 0x1] Peak level dB: {peak}
[Parsed_astats_0 @ 0x1] RMS level dB: {rms}
[Parsed_astats_0 @ 0x1] Noise floor dB: {floor}
[Parsed_astats_0 @ 0x1] Peak count: {clip}
"""


def stats(peak, rms, floor, clip=2):
    return parse_astats(ASTATS.format(peak=peak, rms=rms, floor=floor, clip=clip))


def test_parse_astats_reads_the_overall_numbers():
    assert stats(-6.5, -24.0, -58.0, 3) == {"peak_db": -6.5, "rms_db": -24.0, "noise_db": -58.0, "clipped": 3}


def test_parse_astats_survives_garbage():
    assert parse_astats("nothing here") == {"peak_db": None, "rms_db": None, "noise_db": None, "clipped": 0}


@pytest.mark.parametrize("peak,rms,floor,clip,verdict", [
    (0.0, -7, -21, 6000, "too_loud"),       # clipping: the gain is too high, nothing can fix that afterwards
    (-45, -60, -75, 2, "too_quiet"),
    (-8, -26, -38, 2, "noisy"),             # speech is fine but the background is only ~12 dB below it
    (-8, -24, -58, 2, "good"),
])
def test_judge(peak, rms, floor, clip, verdict):
    assert judge(stats(peak, rms, floor, clip))["verdict"] == verdict


def test_every_verdict_has_advice():
    for s in (stats(0, -7, -21, 9000), stats(-45, -60, -75), stats(-8, -26, -38), stats(-8, -24, -58)):
        assert judge(s)["advice"]


def test_the_clean_mic_name_is_the_one_in_the_pipewire_config():
    assert CLEAN_MIC == "nova_clean_mic"
