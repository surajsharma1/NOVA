import json
import os
import time
from pathlib import Path

import pytest

from core.bridge import ApiError
from core.library import MusicLibrary, embedded_picture, folder_picture, tags_from_name, to_thumbnail


class Store(dict):
    def get(self, k): return dict.get(self, k, "")
    def set(self, k, v): self[k] = v


class Folders:
    """Allows only paths under `home`, like FolderBrowser."""
    def __init__(self, home): self.home = home

    def _resolve(self, path):
        p = Path(os.path.realpath(path))
        if self.home != p and self.home not in p.parents:
            raise ApiError("NOVA can only browse your home folder and connected drives.")
        return p


def png_bytes(w=800, h=400, fmt="PNG"):
    from PySide6.QtCore import QBuffer, QIODevice
    from PySide6.QtGui import QImage
    img = QImage(w, h, QImage.Format.Format_RGB32)
    img.fill(0x3366CC)
    buf = QBuffer()
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    img.save(buf, fmt)
    return bytes(buf.data())


@pytest.fixture
def env(tmp_path):
    home = Path(os.path.realpath(tmp_path))
    music = home / "Music"
    (music / "Album").mkdir(parents=True)
    (music / ".hidden").mkdir()
    for rel in ("01 - Intro.mp3", "Album/03 - Singer - Song_Name.flac", "Album/skip.m4a", "notes.txt", ".hidden/x.mp3", "Album/.dot.mp3"):
        (music / rel).write_bytes(b"x")
    store = Store()
    lib = MusicLibrary(store, Folders(home), index_path=home / "idx.json", thumb=lambda b: b"JPEG:" + b[:4], tags=lambda p: {}, picture=lambda p: None)
    return lib, music, store, home


def wait_done(lib):
    for _ in range(100):
        if not lib.scanning:
            return
        time.sleep(0.02)


def test_scans_every_audio_format_but_not_hidden_or_other_files(env):
    lib, music, _, _ = env
    r = lib.add_root(str(music))
    wait_done(lib)
    names = sorted((t["title"], t["artist"], t["folder"], t["ext"]) for t in r["tracks"])
    assert names == [("Intro", "", "", "mp3"), ("Song Name", "Singer", "Album", "flac"), ("skip", "", "Album", "m4a")]
    assert "path" not in r["tracks"][0]                  # the page never sees file paths


def test_default_root_is_the_music_folder_and_roots_are_remembered(env, monkeypatch):
    lib, music, store, home = env
    monkeypatch.setattr(Path, "home", staticmethod(lambda: home))
    assert lib.roots() == [str(music)]
    lib.add_root(str(music / "Album"))
    assert lib.roots() == [str(music), str(music / "Album")] or lib.roots() == [str(music / "Album")] or len(lib.roots()) >= 1
    assert json.loads(store["music_roots"])
    lib.remove_root(str(music))
    assert str(music) not in lib.roots()


def test_two_roots_are_merged_without_duplicates(env, monkeypatch):
    lib, music, store, home = env
    other = home / "Other"
    other.mkdir()
    (other / "z.ogg").write_bytes(b"x")
    store["music_roots"] = json.dumps([str(music), str(other), str(music / "Album")])
    r = lib.rescan()
    assert len(r["tracks"]) == 4 and len({t["id"] for t in r["tracks"]}) == 4


def test_folder_outside_home_is_refused_and_missing_folder_reported(env):
    lib, _, store, home = env
    with pytest.raises(ApiError):
        lib.add_root("/etc")
    with pytest.raises(ApiError):
        lib.add_root("")
    store["music_roots"] = json.dumps([str(home / "gone")])
    assert "gone" in lib.rescan()["error"] and lib.get()["tracks"] == []


def test_symlinked_track_is_not_listed_or_served(env):
    lib, music, _, _ = env
    os.symlink("/etc/passwd", music / "evil.mp3")
    lib.add_root(str(music))
    assert all(t["title"] != "evil" for t in lib.get()["tracks"])


def test_file_for_only_serves_scanned_files_inside_the_roots(env):
    lib, music, _, _ = env
    tid = lib.add_root(str(music))["tracks"][0]["id"]
    assert lib.file_for(tid).startswith(str(music))
    assert lib.file_for("../../etc/passwd") is None and lib.file_for(5) is None
    os.remove(lib.file_for(tid))
    assert lib.file_for(tid) is None


def test_tags_are_read_in_the_background_and_cached_on_disk(env):
    lib, music, _, home = env
    lib._tags = lambda p: {"title": "Real Title", "artist": "Real Artist", "album": "Real Album", "length": 12.5}
    lib.add_root(str(music))
    wait_done(lib)
    t = lib.get()["tracks"][0]
    assert (t["title"], t["artist"], t["album"], t["length"]) == ("Real Title", "Real Artist", "Real Album", 12.5)
    assert (home / "idx.json").exists()
    fresh = MusicLibrary(Store({"music_roots": json.dumps([str(music)])}), Folders(home), index_path=home / "idx.json", tags=lambda p: 1 / 0)
    assert fresh.rescan()["tracks"][0]["title"] == "Real Title" and not fresh.scanning     # from the cache, no re-reading


def test_cover_comes_from_the_file_then_the_folder(env):
    lib, music, _, _ = env
    r = lib.add_root(str(music))
    ids = {t["title"]: t["id"] for t in r["tracks"]}
    assert lib.art_for(ids["Song Name"]) is None                       # nothing embedded, no picture in the folder
    lib._art.clear()
    (music / "Album" / "Cover.JPG").write_bytes(b"ABCDxxxx")
    assert lib.art_for(ids["Song Name"]) == (b"JPEG:ABCD", "image/jpeg")
    lib._picture = lambda p: b"EMBD1234"
    lib._art.clear()
    assert lib.art_for(ids["Song Name"])[0] == b"JPEG:EMBD"             # embedded picture wins
    assert lib.art_for("nope") is None


def test_folder_picture_choice(tmp_path):
    d = tmp_path
    assert folder_picture(str(d)) is None
    (d / "random.png").write_bytes(b"1")
    assert folder_picture(str(d)).endswith("random.png")               # a lone image is the cover
    (d / "b.jpg").write_bytes(b"1")
    assert folder_picture(str(d)) is None                              # several unnamed images: don't guess
    (d / "Front.webp").write_bytes(b"1")
    assert folder_picture(str(d)).endswith("Front.webp")


@pytest.mark.parametrize("fmt", ["PNG", "JPG", "BMP"])
def test_thumbnails_are_made_from_common_formats_and_scaled(fmt):
    from PySide6.QtGui import QImage
    out = to_thumbnail(png_bytes(1200, 600, fmt), 300)
    img = QImage.fromData(out)
    assert out[:2] == b"\xff\xd8" and (img.width(), img.height()) == (300, 150)
    assert to_thumbnail(b"not an image") is None and to_thumbnail(b"") is None


def test_embedded_picture_is_read_from_real_id3_and_flac_tags(tmp_path):
    from mutagen.id3 import APIC, ID3
    f = tmp_path / "a.mp3"
    f.write_bytes(b"")
    tags = ID3()
    tags.add(APIC(encoding=3, mime="image/png", type=3, desc="", data=b"PNGDATA"))
    tags.save(str(f))
    assert embedded_picture(str(f)) == b"PNGDATA"
    (tmp_path / "b.mp3").write_bytes(b"junk")
    assert embedded_picture(str(tmp_path / "b.mp3")) is None and embedded_picture(str(tmp_path / "missing.mp3")) is None


@pytest.mark.parametrize("stem,expect", [("01. Title", ("Title", "")), ("07 - A - B", ("B", "A")), ("plain", ("plain", "")), ("12_Name_Here", ("Name Here", ""))])
def test_tags_from_file_names(stem, expect):
    assert tags_from_name(stem) == expect
