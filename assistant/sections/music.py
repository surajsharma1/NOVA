"""NOVA's music player (and any other media player on the desktop): "what's playing", "next track in NOVA's player", "volume 40 in the player".
Not the web "play_music" tool, which opens Spotify or YouTube Music in the browser."""
from assistant.sections.base import SectionBase, SectionError
from assistant.toolkit import ToolResult, _t

# action -> (command name for the player, spoken result)
COMMANDS = {"play": ("Play", "Playing."), "pause": ("Pause", "Paused."), "toggle": ("PlayPause", "Done."), "stop": ("Stop", "Stopped."),
            "next": ("Next", "Next track."), "previous": ("Previous", "Previous track."), "volume": ("Volume", "")}
LIVE = ("Playing", "Paused")


class Music(SectionBase):
    TOOLS = (
        _t("now_playing", "what NOVA's music player (or another media player on the desktop) is playing right now", "read"),
        _t("music_command", "control NOVA's own music player: action is play, pause, toggle, stop, next, previous or volume (volume needs value 0-100). "
           "Not for playing a named song from Spotify or YouTube: that is play_music", "act", action=str, value=(int, -1)),
    )

    def _local(self) -> dict:
        try:
            return self.api("music.local.state") or {}
        except SectionError:
            return {}

    def _system(self) -> dict:
        try:
            return self.api("music.state") or {}
        except SectionError:
            return {}

    def _choose(self):
        """("local" | "system", state): NOVA's player when it has something loaded, else the desktop's player, else NOVA's player (to start it)."""
        local = self._local()
        if local.get("online") and local.get("status") in LIVE:
            return "local", local
        system = self._system()
        if system.get("online"):
            return "system", system
        return ("local", local) if local.get("online") else (None, {})

    @staticmethod
    def _line(state: dict) -> str:
        title, artist = state.get("title") or "an unknown track", state.get("artist")
        return f"{title} by {artist}" if artist else title

    def now_playing(self) -> ToolResult:
        which, state = self._choose()
        if which is None or not state.get("title"):
            return ToolResult(True, "Nothing is playing.")
        who = "NOVA's player" if which == "local" else "the media player"
        verb = "Playing" if state.get("status") == "Playing" else "Paused"
        return ToolResult(True, f"{verb} in {who}: {self._line(state)}.", f"{verb}: {self._line(state)}.")

    def music_command(self, action: str, value: int = -1) -> ToolResult:
        act = action.strip().lower()
        if act not in COMMANDS:
            raise SectionError("I can play, pause, skip, go back, stop or set the volume.")
        name, say = COMMANDS[act]
        argument = None
        if act == "volume":
            if not 0 <= value <= 100:
                raise SectionError("Tell me a volume between 0 and 100.")
            argument, say = value / 100, f"Player volume {value} percent."
        which, _ = self._choose()
        if which is None:
            raise SectionError("No music player is running.")
        self.api("music.local.command" if which == "local" else "music.command", {"name": name, "value": argument})
        return ToolResult(True, say)
