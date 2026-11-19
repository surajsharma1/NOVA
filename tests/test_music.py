import io
import os
import json
from pathlib import Path
import math
import struct
import threading
import time
from types import SimpleNamespace as R

import pytest

from core import music
from core.music import MusicClient, MusicError, SpectrumService, art_data_url, bands_from_pcm, validate_prefs

GETALL = {"type": "a{sv}", "data": [{
    "PlaybackStatus": {"type": "s", "data": "Playing"}, "Position": {"type": "x", "data": 42_000_000},
    "Volume": {"type": "d", "data": 0.8}, "Shuffle": {"type": "b", "data": True}, "LoopStatus": {"type": "s", "data": "Track"},
    "CanSeek": {"type": "b", "data": True},
    "Metadata": {"type": "a{sv}", "data": [{
        "mpris:trackid": {"type": "o", "data": "/org/kde/elisa/playlist/3"}, "mpris:length": {"type": "x", "data": 200_000_000},
        "xesam:title": {"type": "s", "data": "Song"}, "xesam:artist": {"type": "as", "data": ["A", "B"]},
        "xesam:album": {"type": "s", "data": "Alb"}, "mpris:artUrl": {"type": "s", "data": "file:///home/x/a.jpg"}}]}}]}


def fake_run(calls, list_out="org.mpris.MediaPlayer2.elisa  123 elisa\norg.mpris.MediaPlayer2.plasma-browser-integration 5 x\n"):
    def run(cmd, **kw):
        calls.append(cmd)
        if "list" in cmd:
            return R(returncode=0, stdout=list_out, stderr="")
        if "GetAll" in cmd:
            return R(returncode=0, stdout=json.dumps(GETALL), stderr="")
        return R(returncode=0, stdout="", stderr="")
    return run


FIXTURE = Path(__file__).parent / "fixtures" / "elisa_getall.json"


def real_run(calls):
    """busctl output exactly as the real Elisa produced it (nested a{sv} are plain dicts)."""
    def run(cmd, **kw):
        calls.append(cmd)
        if "list" in cmd:
            return R(returncode=0, stdout="org.mpris.MediaPlayer2.elisa 123 elisa\n", stderr="")
        if "GetAll" in cmd:
            return R(returncode=0, stdout=FIXTURE.read_text(), stderr="")
        return R(returncode=0, stdout="", stderr="")
    return run


def test_state_parses_the_REAL_busctl_shape():
    st = MusicClient(run=real_run([])).state()
    assert st["online"] and st["title"] == "Test Song" and st["artist"] == "Artist One, Artist Two"
    assert st["album"] == "Test Album" and st["length"] == 230.621 and st["position"] == 226.209
    assert st["status"] == "Playing" and st["url"].endswith("01 Test Song.flac") and st["trackId"] == "/org/kde/elisa/playlist/344"
    assert st["artUrl"] == "" and "01 Test Song" in st["artKey"]


def test_missing_or_odd_metadata_never_crashes():
    import copy
    for md in (None, [], {}, {"type": "a{sv}", "data": []}):
        data = json.loads(FIXTURE.read_text())
        if md is None:
            del data["data"][0]["Metadata"]
        else:
            data["data"][0]["Metadata"] = md
        run = lambda cmd, **k: R(returncode=0, stdout=json.dumps(data) if "GetAll" in cmd else "org.mpris.MediaPlayer2.elisa 1 x\n", stderr="")
        assert MusicClient(run=run).state()["online"] in (True, False)       # no exception


def test_garbage_getall_means_offline_not_a_crash():
    run = lambda cmd, **k: R(returncode=0, stdout="not json" if "GetAll" in cmd else "org.mpris.MediaPlayer2.elisa 1 x\n", stderr="")
    assert MusicClient(run=run).state() == {"online": False}


def test_api_music_state_works_against_real_shape_and_hides_paths():
    from core.api import build_dispatcher
    from core.db import Database

    class S:
        backend_name = "fake"
        get = lambda s, n: None; has = lambda s, n: False; set = lambda *a: None; delete = lambda *a: None
    api = build_dispatcher(Database(":memory:"), music=MusicClient(run=real_run([])), secrets=S())
    r = api.call("music.state", {})
    assert r["ok"] and r["data"]["title"] == "Test Song" and "url" not in r["data"] and "artUrl" not in r["data"]


def test_state_parses_elisa_only():
    calls = []
    st = MusicClient(run=fake_run(calls)).state()
    assert st["online"] and st["title"] == "Song" and st["artist"] == "A, B" and st["length"] == 200
    assert st["position"] == 42 and st["volume"] == 0.8 and st["status"] == "Playing" and st["shuffle"]
    assert st["bus"] == "org.mpris.MediaPlayer2.elisa"                       # not the browser integration


def test_offline_when_no_player_is_on_the_bus():
    assert MusicClient(run=fake_run([], list_out="org.freedesktop.Notifications 1 x\n")).state() == {"online": False}


def test_another_player_is_used_when_elisa_is_not_running():
    st = MusicClient(run=fake_run([], list_out="org.mpris.MediaPlayer2.vlc 1 x\n")).state()
    assert st["online"] and st["bus"] == "org.mpris.MediaPlayer2.vlc"


LIST2 = "org.mpris.MediaPlayer2.elisa 1 e\norg.mpris.MediaPlayer2.spotify 2 s\norg.freedesktop.DBus 3 d\n"


def test_players_lists_every_player_and_marks_the_chosen_one():
    c = MusicClient(run=fake_run([], list_out=LIST2))
    rows = c.players()
    assert [r["bus"] for r in rows] == ["org.mpris.MediaPlayer2.elisa", "org.mpris.MediaPlayer2.spotify"]
    assert [r["selected"] for r in rows] == [True, False]             # Elisa is the automatic choice
    assert rows[0]["title"] == "Song" and rows[0]["status"] == "Playing"


def test_selecting_a_player_changes_what_state_and_commands_use():
    calls = []
    c = MusicClient(run=fake_run(calls, list_out=LIST2))
    c.select("org.mpris.MediaPlayer2.spotify")
    assert c.state()["bus"] == "org.mpris.MediaPlayer2.spotify"
    c.command("Next")
    assert calls[-1][:5] == ["busctl", "--user", "call", "org.mpris.MediaPlayer2.spotify", music.OBJ]
    c.select(None)
    assert c.state()["bus"] == "org.mpris.MediaPlayer2.elisa"


@pytest.mark.parametrize("bad", ["org.mpris.MediaPlayer2.nothere", "org.evil.Thing", "../x", 5, ""])
def test_cannot_select_a_player_that_is_not_running(bad):
    with pytest.raises(MusicError):
        MusicClient(run=fake_run([], list_out=LIST2)).select(bad)


def test_a_vanished_selection_falls_back_to_automatic():
    c = MusicClient(run=fake_run([], list_out="org.mpris.MediaPlayer2.elisa 1 e\n"))
    c.selected = "org.mpris.MediaPlayer2.gone"
    assert c.state()["bus"] == "org.mpris.MediaPlayer2.elisa"


def test_commands_build_exact_argv():
    calls = []
    c = MusicClient(run=fake_run(calls))
    c.command("PlayPause")
    assert calls[-1][-1] == "PlayPause" and calls[-1][0:2] == ["busctl", "--user"]
    c.command("Seek", 5)
    assert calls[-1][-2:] == ["x", "5000000"]
    c.command("Volume", 1.7)
    assert calls[-1][-3:] == ["Volume", "d", "1.000"]
    c.command("SetPosition", 30)
    assert calls[-1][-3:] == ["ox", "/org/kde/elisa/playlist/3", "30000000"]
    c.command("Loop", "Playlist")
    assert calls[-1][-2:] == ["s", "Playlist"]
    c.command("Shuffle", False)
    assert calls[-1][-2:] == ["b", "false"]


@pytest.mark.parametrize("name,val", [("Evil", None), ("Seek", "5"), ("Seek", float("nan")), ("Volume", True),
                                      ("Loop", "Weird"), ("Shuffle", "yes"), ("SetPosition", -3), ("PlayPause; rm -rf", None)])
def test_bad_commands_rejected(name, val):
    with pytest.raises(MusicError):
        MusicClient(run=fake_run([])).command(name, val)


def test_prefs_validation():
    assert validate_prefs({})["style"] == "bars"
    p = validate_prefs({"style": "orb", "barCount": 32, "sensitivity": 99, "customColor": "#aabbcc", "glow": False, "junk": 1})
    assert p["style"] == "orb" and p["barCount"] == 32 and p["sensitivity"] == 3.0 and not p["glow"] and "junk" not in p
    for bad in ({"style": "disco"}, {"barCount": 1000}, {"customColor": "red"}, {"glow": "yes"}, {"barCount": True}):
        with pytest.raises(MusicError):
            validate_prefs(bad)
    with pytest.raises(MusicError):
        validate_prefs("x")


def test_art_only_from_home_images(tmp_path):
    home = tmp_path / "home"
    (home / "Music").mkdir(parents=True)
    img = home / "Music" / "c.png"
    img.write_bytes(b"\x89PNG")
    outside = tmp_path / "outside.png"
    outside.write_bytes(b"x")
    (home / "link.png").symlink_to(outside)
    (home / "notes.txt").write_text("secret")
    assert art_data_url(f"file://{img}", home).startswith("data:image/png;base64,")
    assert art_data_url(f"file://{outside}", home) is None            # outside home
    assert art_data_url(f"file://{home}/link.png", home) is None      # symlink escaping home
    assert art_data_url(f"file://{home}/notes.txt", home) is None     # not an image
    assert art_data_url("https://evil/x.png", home) is None and art_data_url("", home) is None
    assert art_data_url(f"file://{home}/../outside.png", home) is None


def tone(freq, n=2048, rate=music.RATE, amp=0.5):
    return b"".join(struct.pack("<h", int(amp * 32767 * math.sin(2 * math.pi * freq * i / rate))) for i in range(n))


def test_bands_peak_at_tone_frequency():
    def peak(freq):
        b = bands_from_pcm(tone(freq))
        return b.index(max(b))
    low, mid, high = peak(200), peak(1500), peak(8000)
    assert low < mid < high and len(bands_from_pcm(tone(440))) == 64
    assert max(bands_from_pcm(b"\x00" * 4096)) == 0.0 and bands_from_pcm(b"\x00\x00") == [0.0] * 64


class FakeProc:
    def __init__(self, data): self.stdout, self.terminated = io.BytesIO(data), False
    def terminate(self): self.terminated = True


def test_spectrum_service_streams_then_stops_when_idle():
    proc = FakeProc(tone(1000, 2048) * 3)
    svc = SpectrumService(lambda: "mon", popen=lambda *a, **k: proc, idle_s=0.2)
    first = svc.poll()
    assert len(first["levels"]) == 64
    time.sleep(0.15)
    assert svc.poll()["error"] in ("", "Audio capture ended")
    time.sleep(0.5)
    assert proc.terminated and svc.poll()["levels"] is not None


def test_spectrum_without_ffmpeg_reports_error():
    def boom(*a, **k):
        raise FileNotFoundError()
    svc = SpectrumService(lambda: "mon", popen=boom, idle_s=0.2)
    svc.poll()
    time.sleep(0.2)
    assert "ffmpeg" in svc.poll()["error"]


def test_track_art_prefers_cover_file_then_embedded_picture(tmp_path):
    album = tmp_path / "Album"
    album.mkdir()
    track = album / "01 Song.flac"
    track.write_bytes(b"fLaC")
    url = f"file://{track}"
    calls = []

    def run(cmd, **k):
        calls.append(cmd)
        return R(returncode=0, stdout=b"\xff\xd8" + b"x" * 500)
    assert music.track_art(url, run=run).startswith("data:image/jpeg;base64,") and calls   # embedded via ffmpeg
    (album / "Folder.JPG").write_bytes(b"\xff\xd8cover")
    calls.clear()
    art = music.track_art(url, run=run)
    assert art.startswith("data:image/jpeg;base64,") and calls == []                          # cover file wins, ffmpeg not run


def test_track_art_refuses_non_audio_and_odd_urls(tmp_path):
    txt = tmp_path / "secret.txt"
    txt.write_text("x")
    boom = lambda *a, **k: (_ for _ in ()).throw(AssertionError("must not run ffmpeg"))
    assert music.track_art(f"file://{txt}", run=boom) is None          # not an audio file
    assert music.track_art("https://evil/x.flac", run=boom) is None and music.track_art("", run=boom) is None
    assert music.track_art(f"file://{tmp_path}/missing.flac", run=boom) is None
    big = tmp_path / "t.mp3"
    big.write_bytes(b"x")
    assert music.track_art(f"file://{big}", run=lambda *a, **k: R(returncode=0, stdout=b"x" * (7 * 1024 * 1024))) is None
    assert music.track_art(f"file://{big}", run=lambda *a, **k: R(returncode=1, stdout=b"")) is None


def test_installed_players_found_from_desktop_entries(tmp_path):
    (tmp_path / "vlc.desktop").write_text("[Desktop Entry]\nType=Application\nName=VLC\nExec=/bin/true --x %U\nCategories=AudioVideo;Player;\n")
    (tmp_path / "pod.desktop").write_text("[Desktop Entry]\nType=Application\nName=Pod\nExec=sh\nCategories=Audio;Music;Player;\n")
    (tmp_path / "editor.desktop").write_text("[Desktop Entry]\nType=Application\nName=Editor\nExec=sh\nCategories=Utility;\n")
    (tmp_path / "hidden.desktop").write_text("[Desktop Entry]\nType=Application\nName=H\nExec=sh\nNoDisplay=true\nCategories=Audio;Player;\n")
    (tmp_path / "gone.desktop").write_text("[Desktop Entry]\nType=Application\nName=Gone\nExec=/nonexistent/prog\nCategories=Audio;Player;\n")
    found = music.installed_players((str(tmp_path),))
    assert [(a["id"], a["argv"]) for a in found] == [("pod", ["sh"]), ("vlc", ["/bin/true", "--x"])]


def test_open_player_launches_the_chosen_installed_player(monkeypatch):
    monkeypatch.setattr(music, "installed_players", lambda: [{"id": "a", "name": "A", "argv": ["a"]}, {"id": "b", "name": "B", "argv": ["b", "--x"]}])
    spawned = []
    c = MusicClient(run=fake_run([]), spawn=spawned.append)
    c.open_player("b")
    c.open_player()
    assert spawned == [["b", "--x"], ["a"]]
    with pytest.raises(MusicError):
        c.open_player("nope")


def test_the_playing_player_wins_over_the_first_one():
    def run(cmd, **kw):
        if "list" in cmd:
            return R(returncode=0, stdout=LIST2, stderr="")
        if "PlaybackStatus" in cmd:
            return R(returncode=0, stdout=json.dumps({"type": "s", "data": "Playing" if "spotify" in " ".join(cmd) else "Paused"}), stderr="")
        return R(returncode=0, stdout="", stderr="")
    assert MusicClient(run=run).player() == "org.mpris.MediaPlayer2.spotify"


def test_novas_own_web_view_is_never_chosen_as_the_player():
    mine = f"org.mpris.MediaPlayer2.chromium.instance{os.getpid()}"
    out = f"{mine} 1 x\norg.mpris.MediaPlayer2.vlc 2 v\norg.mpris.MediaPlayer2.chromium.instance99999 3 other-browser\n"
    c = MusicClient(run=fake_run([], list_out=out))
    assert mine not in c.buses() and "org.mpris.MediaPlayer2.chromium.instance99999" in c.buses()
    assert c.player() == "org.mpris.MediaPlayer2.vlc"


def test_novas_own_player_service_is_not_listed_as_an_external_player():
    out = "org.mpris.MediaPlayer2.nova 1 nova\norg.mpris.MediaPlayer2.vlc 2 v\n"
    assert MusicClient(run=fake_run([], list_out=out)).buses() == ["org.mpris.MediaPlayer2.vlc"]


def test_state_says_whether_the_player_supports_shuffle_and_repeat():
    data = json.loads(json.dumps(GETALL))
    st = MusicClient(run=fake_run([])).state()
    assert "canShuffle" in st and "canLoop" in st
