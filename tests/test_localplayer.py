import random

import pytest

from core.localplayer import PlayQueue, output_to_switch_to, valid_command


def q(n=5, **kw):
    pq = PlayQueue(random.Random(1))
    pq.set_ids([f"t{i}" for i in range(n)])
    for k, v in kw.items():
        setattr(pq, k, v)
    return pq


def test_sequential_order_and_manual_wrap():
    pq = q(3)
    assert pq.start() == "t0" and [pq.next() for _ in range(3)] == ["t1", "t2", "t0"]
    assert pq.previous() == "t0" and pq.previous() == "t0"        # at the start it stays on the first song


def test_song_ending_at_the_end_stops_unless_repeating():
    pq = q(2)
    pq.jump("t1")
    assert pq.next(auto=True) is None
    pq.loop = "Playlist"
    assert pq.next(auto=True) == "t0"


def test_repeat_track_replays_the_same_song_on_auto_only():
    pq = q(3, loop="Track")
    pq.jump("t1")
    assert pq.next(auto=True) == "t1" and pq.next() == "t2"


def test_shuffle_plays_every_song_once_before_repeating():
    pq = q(6, shuffle=True)
    first = pq.start()
    seen = [first] + [pq.next() for _ in range(5)]
    assert sorted(seen) == [f"t{i}" for i in range(6)]
    assert pq.next(auto=True) is None                              # list finished, repeat is off


def test_shuffle_starts_at_a_random_song_not_always_the_first():
    starts = {PlayQueue(random.Random(s)) for s in range(1)}
    firsts = set()
    for s in range(30):
        pq = PlayQueue(random.Random(s)); pq.set_ids([f"t{i}" for i in range(8)]); pq.shuffle = True
        firsts.add(pq.start())
    assert len(firsts) > 3


def test_turning_shuffle_on_keeps_the_current_song_and_changes_the_order():
    pq = q(8)
    pq.jump("t3")
    pq.set_shuffle(True)
    assert pq.current == "t3"
    nxt = [pq.next() for _ in range(7)]
    assert sorted(nxt + ["t3"]) == [f"t{i}" for i in range(8)] and nxt != ["t4", "t5", "t6", "t7", "t0", "t1", "t2"]
    pq.set_shuffle(False)
    cur = pq.current
    assert pq.next() == f"t{(int(cur[1:]) + 1) % 8}"


def test_shuffle_previous_goes_back_through_what_played():
    pq = q(6, shuffle=True)
    a = pq.start(); b = pq.next(); c = pq.next()
    assert pq.previous() == b and pq.previous() == a


def test_wrapped_shuffle_does_not_start_with_the_song_that_just_ended():
    pq = q(4, shuffle=True, loop="Playlist")
    pq.start()
    last = [pq.next() for _ in range(3)][-1]
    assert pq.next(auto=True) != last


def test_library_changes_keep_the_playing_song():
    pq = q(3)
    pq.jump("t2")
    pq.set_ids(["t9", "t2", "t5"])
    assert pq.current == "t2" and pq.next() == "t5"
    pq.set_ids(["a"])
    assert pq.current is None and pq.start() == "a"


def test_empty_queue_is_safe():
    pq = PlayQueue()
    assert pq.start() is None and pq.next() is None and pq.previous() is None and not pq.jump("x")


@pytest.mark.parametrize("name,val,ok", [("Play", "abc", True), ("Play", None, True), ("Play", "", False), ("Play", 5, False), ("Volume", 0.5, True), ("Volume", True, False),
                                         ("Volume", float("nan"), False), ("SetPosition", -1, False), ("SetPosition", 3, True), ("Shuffle", 1, False),
                                         ("Shuffle", True, True), ("Loop", "Track", True), ("Loop", "Evil", False), ("Rm", None, False), ("Next", None, True)])
def test_commands_are_validated(name, val, ok):
    assert valid_command(name, val) is ok


@pytest.mark.parametrize("default,current,expected", [
    (b"bt-headset", b"speakers", b"bt-headset"),   # headset connected: follow it
    (b"speakers", b"bt-headset", b"speakers"),     # headset gone: back to speakers
    (b"speakers", b"speakers", None),              # nothing changed
    (b"", b"speakers", None),                      # no output device at all
])
def test_player_follows_the_system_default_output(default, current, expected):
    assert output_to_switch_to(default, current) == expected


def test_wanted_output_prefers_combined_sink_when_visible():
    from core.localplayer import wanted_output
    assert wanted_output(b"default", b"nova_combined", {b"default", b"nova_combined"}) == b"nova_combined"
    assert wanted_output(b"default", b"nova_combined", {b"default"}) == b"default"
    assert wanted_output(b"default", None, {b"default"}) == b"default"
