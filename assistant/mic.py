"""Which microphone Nova listens on. By default ALWAYS this device's own microphone: a Bluetooth headset's mic forces the headset into call
mode (16 kHz, tinny sound for everything you play), and an always-open mic would keep it there. You can pick any other input in
Settings → Microphone (saved as `mic_source`); NOVA_MIC=<source name> overrides everything."""
import os
import subprocess

BLUETOOTH_PREFIXES = ("bluez_input.", "bluez_source.")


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
    """Return (ffmpeg pulse source, human-readable reason): NOVA_MIC, else the one chosen in Settings (if still plugged in), else the built-in mic."""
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
    builtin = next((i for i in inputs if i["builtin"]), None)
    if builtin:
        return builtin["name"], f"{why_not}this device's built-in microphone"
    return "default", f"{why_not}no built-in microphone found: system default input ({_pactl(run, 'get-default-source').strip() or 'unknown'})"
