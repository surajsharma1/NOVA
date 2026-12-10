"""NOVA's own music player. It lives in the backend (Qt Multimedia + FFmpeg, so mp3, flac, m4a/ALAC, ogg, opus, wav, wma...
all play), which means music keeps playing while you move between pages, and the web page only sends commands and reads state.

PlayQueue holds the order rules (shuffle, repeat, next/previous) with no Qt in it, so it can be tested on its own."""
import math
import random

from core.audio_combine import CombinedOutput

LOOPS = ("None", "Track", "Playlist")
DEVICE_CHECK_MS = 2000   # how often to re-check which output is the system default
MAX_SKIPS = 20          # unplayable files skipped in a row before giving up


class PlayQueue:
    """Which song is next. Shuffle plays every song once in a random order (the current one first), then reshuffles."""

    def __init__(self, rng=None):
        self._rng = rng or random.Random()
        self.ids: list = []
        self.shuffle = False
        self.loop = "None"
        self._order: list = []      # indices into ids, in play order
        self._pos = -1              # position inside _order; -1 = nothing chosen yet

    @property
    def current(self):
        return self.ids[self._order[self._pos]] if 0 <= self._pos < len(self._order) else None

    def _build(self, first=None) -> None:
        """New play order. `first` is the index of the song that is playing now (None: start over / wrap round)."""
        idx = list(range(len(self.ids)))
        if not self.shuffle:
            self._order, self._pos = idx, (first if first is not None else 0) if idx else -1
            return
        last = self._order[-1] if self._order else None
        if first is not None:
            idx.remove(first)
        self._rng.shuffle(idx)
        if first is not None:
            idx.insert(0, first)
        elif len(idx) > 1 and idx[0] == last:        # don't repeat the song that just ended
            idx[0], idx[1] = idx[1], idx[0]
        self._order, self._pos = idx, (0 if idx else -1)

    def set_ids(self, ids: list) -> None:
        """Replace the song list; the song that is playing keeps playing if it is still there."""
        cur = self.current
        self.ids = list(ids)
        if cur in self.ids:
            self._build(self.ids.index(cur))
        else:
            self._order, self._pos = [], -1

    def jump(self, track_id) -> bool:
        if track_id not in self.ids:
            return False
        self._build(self.ids.index(track_id))
        return True

    def start(self):
        """First song when nothing has been chosen: random if shuffle is on."""
        if not self.ids:
            return None
        self._build(self._rng.randrange(len(self.ids)) if self.shuffle else 0)
        return self.current

    def set_shuffle(self, on: bool) -> None:
        cur = self.current
        self.shuffle = bool(on)
        if cur is not None:
            self._build(self.ids.index(cur))

    def next(self, auto: bool = False):
        """The song to play after this one; None only when a song ended on its own at the end of the list (repeat off)."""
        if not self.ids:
            return None
        if auto and self.loop == "Track" and self.current is not None:
            return self.current
        if self._pos + 1 < len(self._order):
            self._pos += 1
            return self.current
        if auto and self.loop != "Playlist":
            return None
        self._build(None)                       # wrap round (reshuffled when shuffle is on)
        return self.current

    def previous(self):
        if self._pos > 0:
            self._pos -= 1
        return self.current


def wanted_output(default_id, combined_id, available_ids):
    """The device the sound should go to: the all-Bluetooth sink when it exists (and Qt can see it yet), else the system default."""
    return combined_id if combined_id and combined_id in available_ids else default_id


def output_to_switch_to(default_id, current_id):
    """The device id the player should move to, or None when it is already on the system's default output (or none exists).
    Qt keeps an audio output on the device it was created with, so a Bluetooth headset that connects later gets no sound."""
    return default_id if default_id and default_id != current_id else None


class LocalPlayer:
    """Qt side. Commands may come from any thread (they are queued onto the GUI thread); state() returns the latest snapshot."""

    def __init__(self, library, parent=None):
        from PySide6.QtCore import QObject, QTimer, QUrl, Signal
        from PySide6.QtMultimedia import QAudioOutput, QMediaDevices, QMediaPlayer

        outer = self

        class Worker(QObject):
            cmd = Signal(str, object)

            def __init__(self):
                super().__init__(parent)
                self.cmd.connect(outer._handle)

        self._QUrl, self._Status, self._State = QUrl, QMediaPlayer.MediaStatus, QMediaPlayer.PlaybackState
        self._lib, self._q = library, PlayQueue()
        self._worker = Worker()
        self._player = QMediaPlayer(self._worker)
        self._out = QAudioOutput(self._worker)
        self._player.setAudioOutput(self._out)
        # follow the system's default output: Bluetooth headsets connect and disconnect while NOVA is running
        self._devices = QMediaDevices(self._worker)
        self._combined = CombinedOutput()
        self._all_outputs = False
        self._devices.audioOutputsChanged.connect(self._follow_default_output)
        self._follow_default_output()
        self._volume, self._error, self._skips = 1.0, "", 0
        self._snap = self._build_state()
        self._player.mediaStatusChanged.connect(self._on_status)
        self._player.errorOccurred.connect(self._on_error)
        self._player.playbackStateChanged.connect(lambda *_: self._publish())
        self._timer = QTimer(self._worker)
        self._timer.setInterval(250)
        self._timer.timeout.connect(self._publish)
        self._timer.start()
        # some Qt backends don't signal a changed default (only a changed list), so also re-check now and then
        self._device_timer = QTimer(self._worker)
        self._device_timer.setInterval(DEVICE_CHECK_MS)
        self._device_timer.timeout.connect(self._follow_default_output)
        self._device_timer.start()

    # ---- public (any thread)
    def command(self, name: str, value=None) -> None:
        self._worker.cmd.emit(name, value)

    def state(self) -> dict:
        return self._snap

    # ---- GUI thread
    def _handle(self, name: str, value) -> None:
        q, p = self._q, self._player
        if name == "Play" and value is None:
            self._resume()
        elif name == "Play":
            self._refresh_queue()
            if q.jump(value):
                self._skips = 0
                self._load(value)
            else:
                self._error = "That song isn't in your library any more."
        elif name == "PlayPause":
            if p.playbackState() == self._State.PlayingState:
                p.pause()
            else:
                self._resume()
        elif name == "Pause":
            p.pause()
        elif name == "Stop":
            p.stop()
        elif name in ("Next", "Previous"):
            if p.source().isEmpty():
                self._resume()
            elif name == "Previous" and p.position() > 3000:
                p.setPosition(0)
            else:
                nxt = q.next() if name == "Next" else q.previous()
                if nxt:
                    self._skips = 0
                    self._load(nxt)
        elif name == "SetPosition":
            p.setPosition(int(value * 1000))
        elif name == "Volume":
            self._volume = min(max(float(value), 0.0), 1.0)
            self._out.setVolume(self._volume)
        elif name == "AllOutputs":
            self._all_outputs = bool(value)
            self._follow_default_output()
        elif name == "Shuffle":
            q.set_shuffle(bool(value))
        elif name == "Loop" and value in LOOPS:
            q.loop = value
        self._publish()

    def _follow_default_output(self) -> None:
        """Move the sound to the system's current default output (e.g. a Bluetooth headset that just connected)."""
        by_id = {bytes(d.id()): d for d in self._devices.audioOutputs()}
        default = self._devices.defaultAudioOutput()
        # two or more Bluetooth devices connected: play to all of them through one combined sink
        combined = self._combined.sync(self._all_outputs)
        wanted = wanted_output(bytes(default.id()), combined.encode() if combined else None, by_id)
        if output_to_switch_to(wanted, bytes(self._out.device().id())) is not None:
            self._out.setDevice(by_id.get(wanted, default))

    def _resume(self) -> None:
        """Keep playing the current song, or start the first one when nothing has been chosen yet. Does nothing while playing."""
        p, q = self._player, self._q
        if p.playbackState() == self._State.PlayingState:
            return
        if not p.source().isEmpty() and q.current is not None:
            p.play()
            return
        self._refresh_queue()
        first = q.start()
        if first:
            self._skips = 0
            self._load(first)
        else:
            self._error = "No songs found yet. Add a music folder in Settings."

    def _refresh_queue(self) -> None:
        self._q.set_ids([t["id"] for t in self._lib.tracks_in_order()])

    def _load(self, track_id: str) -> None:
        path = self._lib.file_for(track_id)
        if not path:
            self._fail("That file is missing.")
            return
        self._error = ""
        self._player.setSource(self._QUrl.fromLocalFile(path))
        self._player.play()

    def _fail(self, why: str) -> None:
        """Skip a song that won't play; give up (and say so) if many in a row fail."""
        self._skips += 1
        if self._skips >= min(MAX_SKIPS, max(len(self._q.ids), 1)):
            self._error = f"Can't play these files ({why})"
            self._player.stop()
            return
        nxt = self._q.next()
        if nxt:
            self._load(nxt)

    def _on_status(self, status) -> None:
        if status == self._Status.EndOfMedia:
            if self._q.loop == "Track":
                self._player.setPosition(0)
                self._player.play()
            else:
                nxt = self._q.next(auto=True)
                if nxt:
                    self._skips = 0
                    self._load(nxt)
        elif status == self._Status.InvalidMedia:
            self._fail("unsupported or damaged file")
        elif status in (self._Status.LoadedMedia, self._Status.BufferedMedia):
            self._skips = 0
        self._publish()

    def _on_error(self, _err, message: str) -> None:
        if self._player.mediaStatus() != self._Status.InvalidMedia:
            self._fail(message or "playback error")

    def _publish(self) -> None:
        self._snap = self._build_state()

    def _build_state(self) -> dict:
        p, t = self._player, self._lib.track(self._q.current) if self._q.current else None
        playing = p.playbackState() == self._State.PlayingState
        paused = p.playbackState() == self._State.PausedState
        length = p.duration() / 1000 if p.duration() > 0 else (t or {}).get("length", 0)
        return {"online": True, "id": (t or {}).get("id", ""), "status": "Playing" if playing else "Paused" if paused or t else "Stopped",
                "title": (t or {}).get("title", ""), "artist": (t or {}).get("artist", ""), "album": (t or {}).get("album", "") or (t or {}).get("folder", ""),
                "length": length, "position": p.position() / 1000, "volume": self._volume, "shuffle": self._q.shuffle, "loop": self._q.loop,
                "canSeek": bool(p.isSeekable()), "error": self._error, "allOutputs": self._all_outputs}


def valid_command(name, value) -> bool:
    """Whether (name, value) from the web page is an allowed local-player command."""
    num = isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)
    if name in ("PlayPause", "Pause", "Stop", "Next", "Previous"):
        return True
    return ((name == "Play" and (value is None or isinstance(value, str) and 0 < len(value) <= 40)) or (name == "SetPosition" and num and value >= 0)
            or (name == "Volume" and num) or (name in ("Shuffle", "AllOutputs") and isinstance(value, bool)) or (name == "Loop" and value in LOOPS))
