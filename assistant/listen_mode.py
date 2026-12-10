"""When NOVA's microphone is open.

  manual (default)  the microphone and the speech models are idle until you ask: the keyboard shortcut (Meta+Space / Ctrl+Alt+Space), the tray's "Talk to Nova",
                    or `start.sh --wake`. The conversation closes after MANUAL_IDLE_CLOSE_S of silence (or "Nova close", Esc) and the microphone is released again.
                    Nothing is heard in between, so TV, music and other people can never start her, and the CPU stays quiet.
  always            the old behaviour: the microphone stays open and "Hey Nova" wakes her. Tray: "Always listen for Hey Nova"; or NOVA_LISTEN=always.

NOVA_LISTEN beats the saved tray choice; NOVA_IDLE_CLOSE_S=<seconds> beats the default silence timeout in either mode."""
import os

MANUAL, ALWAYS = "manual", "always"
SETTING = "listen_always"
MANUAL_IDLE_CLOSE_S = 30.0
ALWAYS_IDLE_CLOSE_S = 120.0       # an open conversation closes by itself after 2 minutes of silence: the floating window goes and the models are released


def listen_mode(env=os.environ, saved_always: bool = False) -> str:
    forced = env.get("NOVA_LISTEN", "").strip().lower()
    if forced in (MANUAL, ALWAYS):
        return forced
    return ALWAYS if saved_always else MANUAL


def idle_close_s(mode: str, env=os.environ):
    """Seconds of silence after which an open conversation closes by itself."""
    raw = env.get("NOVA_IDLE_CLOSE_S", "").strip()
    if raw.replace(".", "", 1).isdigit() and float(raw) > 0:
        return float(raw)
    return MANUAL_IDLE_CLOSE_S if mode == MANUAL else ALWAYS_IDLE_CLOSE_S
