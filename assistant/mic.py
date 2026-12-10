"""Which microphone Nova listens on. By default ALWAYS this device's own microphone: a Bluetooth headset's mic forces the headset into call
mode (16 kHz, tinny sound for everything you play), and an always-open mic would keep it there. You can pick any other input in
Settings → Microphone (saved as `mic_source`); NOVA_MIC=<source name> overrides everything."""
import os
import subprocess

BLUETOOTH_PREFIXES = ("bluez_input.", "bluez_source.")
CLEAN_MIC = "nova_clean_mic"      # the echo-cancelling virtual microphone (tools/enable_echo_cancel.sh): WebRTC noise suppression, automatic gain and echo cancellation
ECHO_SINK = "nova_echo_sink"      # …it can only cancel what is played through this speaker: it is the reference for "what came from the speakers, not from the user"


def denoise_enabled(env=os.environ) -> bool:
    """Noise suppression on the microphone signal (rumble filter + RNNoise). NOVA_MIC_DENOISE=0 (or off/false/no) turns it off: among other people it can
    only blur the speaker's own voice, since the people around are speech too."""
    return env.get("NOVA_MIC_DENOISE", "1").strip().lower() not in ("0", "off", "false", "no")


def _pactl(run, *args):
    try:
        r = run(["pactl", *args], capture_output=True, text=True, timeout=3)
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return r.stdout if r.returncode == 0 else ""


def list_inputs(run=subprocess.run) -> list:
    """[{"name", "label", "builtin", "bluetooth"}] for every real input (monitors of speakers are not microphones)."""
    out, name = [], None
    for line in _pactl(run, "list", "sources").splitlines():
        line = line.strip()
        if line.startswith("Name:"):
            name = line.split(":", 1)[1].strip()
        elif line.startswith("Description:") and name and not name.endswith(".monitor"):
            out.append({"name": name, "label": line.split(":", 1)[1].strip(), "builtin": name.startswith("alsa_input."),
                        "bluetooth": name.startswith(BLUETOOTH_PREFIXES)})
            name = None
    return out


def pick_source(run=subprocess.run, env=os.environ, chosen: str = ""):
    """Return (ffmpeg pulse source, human-readable reason): NOVA_MIC, else the one chosen in Settings (if still plugged in), else NOVA Clean Mic when it
    exists (it hears a voice from across the room and through music far better than the bare microphone), else the built-in mic."""
    override = env.get("NOVA_MIC", "").strip()
    if override:
        return override, "set by NOVA_MIC"
    inputs = list_inputs(run)
    if chosen:
        if any(i["name"] == chosen for i in inputs):
            return chosen, "chosen in Settings"
        why_not = f"the microphone chosen in Settings ({chosen}) is not connected; "
    else:
        why_not = ""
    if any(i["name"] == CLEAN_MIC for i in inputs):
        return CLEAN_MIC, f"{why_not}NOVA Clean Mic (echo cancellation, noise suppression and automatic gain)"
    builtin = next((i for i in inputs if i["builtin"]), None)
    if builtin:
        return builtin["name"], f"{why_not}this device's built-in microphone"
    return "default", f"{why_not}no built-in microphone found: system default input ({_pactl(run, 'get-default-source').strip() or 'unknown'})"


def echo_cancel_ready(run=subprocess.run) -> bool:
    """Is the music's sound being fed to the echo canceller? Only then can Nova's microphone tell her user from the song: the speakers must be the
    echo-cancel speaker (the default output) for the canceller to know what to subtract."""
    return _pactl(run, "get-default-sink").strip() == ECHO_SINK


# ---- microphone test: record a few seconds, say what the recording tells about the microphone, play it back ----
TEST_FILE = os.path.join(os.path.expanduser("~"), ".local/share/nova/mic-test.wav")
MAX_TEST_S = 10
_STAT = {"peak_db": "Peak level dB:", "rms_db": "RMS level dB:", "noise_db": "Noise floor dB:"}
_ADVICE = {
    "too_loud": "Too loud: the sound is clipping and distorted, which no noise filter can repair. Lower the input volume until the meter peaks well below the top.",
    "too_quiet": "Too quiet: speech will be lost in the noise. Raise the input volume a little, or speak closer to the microphone.",
    "noisy": "Your voice is clear but the background noise is close behind it. Choose “NOVA Clean Mic” as the microphone (in Nova and in Teams, Chrome and the rest) to filter it out.",
    "good": "Clear and well balanced: your voice stands well above the background.",
}


def parse_astats(text: str) -> dict:
    """The overall numbers out of ffmpeg's astats report (the last value of each name is the 'Overall' block's)."""
    out = {key: None for key in _STAT}
    clipped = 0
    for line in text.splitlines():
        for key, label in _STAT.items():
            if label in line:
                try:
                    out[key] = float(line.split(label, 1)[1].split()[0])
                except (ValueError, IndexError):
                    pass
        if "Peak count:" in line:
            try:
                clipped = int(float(line.split("Peak count:", 1)[1].split()[0]))
            except (ValueError, IndexError):
                pass
    return {**out, "clipped": clipped}


def judge(stats: dict) -> dict:
    """Verdict + advice. Clipping first (nothing fixes it afterwards), then too quiet, then too much noise under the voice."""
    peak, rms, floor = stats.get("peak_db"), stats.get("rms_db"), stats.get("noise_db")
    if peak is None or rms is None:
        verdict = "none"
        advice = "Nothing was recorded. Check that the microphone is not muted and try again."
    elif stats.get("clipped", 0) > 50 or peak > -1.0:
        verdict = "too_loud"
    elif peak < -30 or rms < -50:
        verdict = "too_quiet"
    elif floor is not None and rms - floor < 20:
        verdict = "noisy"
    else:
        verdict = "good"
    return {**stats, "verdict": verdict, "advice": _ADVICE.get(verdict, locals().get("advice", ""))}


def record_test(source: str = "", seconds: int = 4, run=subprocess.run, path: str = TEST_FILE) -> dict:
    """Record `seconds` from `source` ("" = the one Nova listens on) and analyse it. The file is kept at `path` so it can be played back."""
    seconds = max(1, min(MAX_TEST_S, int(seconds)))
    src = source or pick_source()[0]
    os.makedirs(os.path.dirname(path), exist_ok=True)
    try:
        run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-f", "pulse", "-i", src, "-t", str(seconds), "-ac", "1", "-ar", "16000", "-y", path],
            capture_output=True, timeout=seconds + 8, check=True)
        r = run(["ffmpeg", "-hide_banner", "-i", path, "-af", "astats=metadata=0", "-f", "null", "-"], capture_output=True, text=True, timeout=15)
    except (OSError, subprocess.SubprocessError):
        return {**judge({}), "ok": False, "source": src}
    return {**judge(parse_astats(r.stderr)), "ok": True, "source": src, "seconds": seconds}


def play_test(run=subprocess.run, path: str = TEST_FILE) -> bool:
    """Play the last test recording through the current output."""
    if not os.path.isfile(path):
        return False
    for argv in (["paplay", path], ["ffplay", "-nodisp", "-autoexit", "-loglevel", "quiet", path]):
        try:
            if run(argv, capture_output=True, timeout=MAX_TEST_S + 5).returncode == 0:
                return True
        except (OSError, subprocess.SubprocessError):
            continue
    return False
