from types import SimpleNamespace as NS

import time

import pytest
from jeepney import DBusAddress, MessageType, new_method_call

from core import mpris
from core.mpris import BUS_NAME, NO_TRACK, MprisServer, metadata, player_properties, track_path

ADDR = DBusAddress(mpris.OBJECT_PATH, bus_name=BUS_NAME, interface=mpris.PLAYER_IFACE)
PROPS = DBusAddress(mpris.OBJECT_PATH, bus_name=BUS_NAME, interface=mpris.PROPS_IFACE)

STATE = {"id": "ab12", "status": "Playing", "title": "Song", "artist": "Me", "album": "Alb", "length": 200.0,
         "position": 5.0, "volume": 0.8, "shuffle": False, "loop": "None", "canSeek": True}


class FakePlayer:
    def __init__(self, **state):
        self.s, self.cmds = {**STATE, **state}, []

    def state(self):
        return self.s

    def command(self, name, value=None):
        self.cmds.append((name, value))


class FakeConn:
    def __init__(self, owner=1):
        self.sent, self.closed, self._owner = [], False, owner

    def send_and_get_reply(self, msg, timeout=None):
        return NS(header=NS(message_type=MessageType.method_return), body=(self._owner,))

    def send(self, msg):
        self.sent.append(msg)

    def close(self):
        self.closed = True


def server(player=None, conn=None, **kw):
    s = MprisServer(player or FakePlayer(), connect=lambda bus: conn or FakeConn(), **kw)
    s._conn = conn or FakeConn()
    return s


def call(s, addr, member, signature=None, body=()):
    s._handle(new_method_call(addr, member, signature, body))
    return s._conn.sent[-1]


# ---- what is announced
def test_metadata_uses_the_types_the_spec_requires():
    md = metadata(STATE, "file:///c.jpg")
    assert md["mpris:length"] == ("x", 200_000_000) and md["xesam:artist"] == ("as", ["Me"])
    assert md["mpris:trackid"] == ("o", "/org/nova/track/ab12") and md["mpris:artUrl"] == ("s", "file:///c.jpg")


def test_metadata_without_a_song_is_just_the_no_track_marker():
    assert metadata({"id": ""}) == {"mpris:trackid": ("o", NO_TRACK)}
    assert "xesam:artist" not in metadata({}) and track_path("a/b c") == "/org/nova/track/a_b_c"


def test_headset_buttons_are_always_allowed_even_when_nothing_has_played():
    p = player_properties({})
    assert all(p[k] == ("b", True) for k in ("CanPlay", "CanPause", "CanGoNext", "CanGoPrevious", "CanControl"))
    assert p["PlaybackStatus"] == ("s", "Stopped") and p["CanSeek"] == ("b", False)


# ---- lifecycle
def test_start_fails_quietly_without_a_bus_or_when_the_name_is_taken():
    def no_bus(_):
        raise KeyError("DBUS_SESSION_BUS_ADDRESS")
    assert MprisServer(FakePlayer(), connect=no_bus).start() is False
    taken = FakeConn(owner=3)
    s = MprisServer(FakePlayer(), connect=lambda _: taken)
    assert s.start() is False and taken.closed and not s.running


def test_start_and_stop_serve_then_release_the_bus(tmp_path):
    conn = FakeConn()
    conn.receive = lambda timeout=None: (_ for _ in ()).throw(TimeoutError())
    s = MprisServer(FakePlayer(), connect=lambda _: conn, art_dir=tmp_path)
    assert s.start() and s.running
    s.stop()
    assert conn.closed and not s.running


# ---- commands from media keys / headsets
@pytest.mark.parametrize("member,cmd", [("PlayPause", "PlayPause"), ("Play", "Play"), ("Pause", "Pause"), ("Stop", "Stop"),
                                        ("Next", "Next"), ("Previous", "Previous")])
def test_transport_methods_reach_the_player(member, cmd):
    p = FakePlayer()
    reply = call(server(p), ADDR, member)
    assert p.cmds == [(cmd, None)] and reply.header.message_type == MessageType.method_return


def test_seek_is_relative_and_moves_to_next_song_past_the_end():
    p = FakePlayer()
    s = server(p)
    call(s, ADDR, "Seek", "x", (10_000_000,))
    call(s, ADDR, "Seek", "x", (-60_000_000,))
    call(s, ADDR, "Seek", "x", (300_000_000,))
    assert p.cmds == [("SetPosition", 15.0), ("SetPosition", 0.0), ("Next", None)]


def test_set_position_only_for_the_current_song():
    p = FakePlayer()
    s = server(p)
    call(s, ADDR, "SetPosition", "ox", ("/org/nova/track/other", 1_000_000))
    call(s, ADDR, "SetPosition", "ox", ("/org/nova/track/ab12", 42_000_000))
    assert p.cmds == [("SetPosition", 42.0)]


def test_writable_properties_are_validated_and_forwarded():
    p = FakePlayer()
    s = server(p)
    call(s, PROPS, "Set", "ssv", (mpris.PLAYER_IFACE, "Volume", ("d", 7.0)))
    call(s, PROPS, "Set", "ssv", (mpris.PLAYER_IFACE, "LoopStatus", ("s", "Track")))
    call(s, PROPS, "Set", "ssv", (mpris.PLAYER_IFACE, "Shuffle", ("b", True)))
    assert p.cmds == [("Volume", 1.0), ("Loop", "Track"), ("Shuffle", True)]
    for name, var in (("CanPlay", ("b", False)), ("LoopStatus", ("s", "bogus")), ("Volume", ("s", "x")), ("Volume", ("d", float("nan")))):
        assert call(s, PROPS, "Set", "ssv", (mpris.PLAYER_IFACE, name, var)).header.message_type == MessageType.error
    assert len(p.cmds) == 3


def test_get_getall_introspect_and_unknown_calls():
    s = server()
    assert call(s, PROPS, "GetAll", "s", (mpris.PLAYER_IFACE,)).body[0]["Volume"] == ("d", 0.8)
    assert call(s, PROPS, "Get", "ss", (mpris.ROOT_IFACE, "Identity")).body[0] == ("s", "NOVA")
    assert call(s, PROPS, "Get", "ss", (mpris.PLAYER_IFACE, "Nope")).header.message_type == MessageType.error
    assert call(s, PROPS, "GetAll", "s", ("x.y",)).header.message_type == MessageType.error
    intro = DBusAddress(mpris.OBJECT_PATH, bus_name=BUS_NAME, interface=mpris.INTROSPECT_IFACE)
    assert "org.mpris.MediaPlayer2.Player" in call(s, intro, "Introspect").body[0]
    assert call(s, ADDR, "Bogus").header.message_type == MessageType.error
    root = DBusAddress(mpris.OBJECT_PATH, bus_name=BUS_NAME, interface=mpris.ROOT_IFACE)
    assert call(s, root, "Raise").header.message_type == MessageType.method_return


# ---- announcing changes
def test_only_real_changes_are_announced_and_position_never_is():
    p = FakePlayer()
    s = server(p)
    s._sent = s._announced()
    s._announce_changes()
    assert s._conn.sent == []
    p.s = {**p.s, "status": "Paused"}
    s._announce_changes()
    sig = s._conn.sent[-1]
    assert sig.header.fields[mpris.HeaderFields.member] == "PropertiesChanged"
    assert set(sig.body[1]) == {"PlaybackStatus"}                   # Position is never part of it


def test_a_jump_in_position_is_announced_as_seeked_but_normal_playback_is_not():
    now = [100.0]
    p = FakePlayer(position=10.0)
    s = server(p, clock=lambda: now[0])
    s._sent = s._announced()
    s._announce_changes()
    now[0] += 1.0
    p.s = {**p.s, "position": 11.0}
    s._announce_changes()
    assert s._conn.sent == []
    now[0] += 1.0
    p.s = {**p.s, "position": 120.0}
    s._announce_changes()
    seeked = s._conn.sent[-1]
    assert seeked.header.fields[mpris.HeaderFields.member] == "Seeked" and seeked.body == (120_000_000,)


def test_cover_file_is_written_per_song_and_removed(tmp_path):
    lib = NS(art_for=lambda sid: (b"JPEGDATA", "image/jpeg") if sid == "ab12" else None)
    p = FakePlayer()
    s = server(p, library=lib, art_dir=tmp_path)
    s._cover_url(p.s)
    for _ in range(100):
        if s._cover[1]:
            break
        time.sleep(0.02)
    assert s._cover_url(p.s).startswith("file://") and (tmp_path / "nova-cover-ab12.jpg").read_bytes() == b"JPEGDATA"
    assert (tmp_path / "nova-cover-ab12.jpg").stat().st_mode & 0o777 == 0o600
    p.s = {**p.s, "id": "none"}
    assert s._cover_url(p.s) == "" and not list(tmp_path.iterdir())


def test_cover_is_prepared_off_the_serving_thread(tmp_path):
    import threading
    gate = threading.Event()
    lib = NS(art_for=lambda sid: (gate.wait(3), (b"JPEG", "image/jpeg"))[1])
    p = FakePlayer()
    s = server(p, library=lib, art_dir=tmp_path)
    assert s._cover_url(p.s) == ""                            # returns at once even though the cover is slow
    gate.set()
    for _ in range(100):
        if s._cover[1]:
            break
        time.sleep(0.02)
    assert s._cover[1].startswith("file://")
    p.s = {**p.s, "id": "other"}                              # a late cover for an old song is thrown away
    s._cover_url(p.s)
    assert not list(tmp_path.glob("nova-cover-ab12*"))
