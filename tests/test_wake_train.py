import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools" / "wake"))
import train  # noqa: E402


def test_picks_the_highest_threshold_that_still_meets_the_recall_target():
    rows = [(0.2, 0.99), (0.5, 0.97), (0.8, 0.952), (0.9, 0.90)]
    assert train.choose_threshold(rows) == 0.8


def test_falls_back_to_the_lowest_threshold_when_none_reach_the_target():
    assert train.choose_threshold([(0.2, 0.9), (0.5, 0.8)]) == 0.2
