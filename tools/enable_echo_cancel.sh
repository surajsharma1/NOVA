#!/usr/bin/env bash
# Lets Nova hear "Nova" over music playing from this laptop's speakers.
#
# Nova's microphone also picks up the speakers. PipeWire's WebRTC echo canceller can subtract what the speakers play, but ONLY if the speakers are
# fed through it. This writes the echo-cancel config (microphone = NOVA Clean Mic, speakers = NOVA Echo Cancel Speaker, which forwards to your real
# speakers) and makes the echo-cancel speaker the default output. Undo with:  tools/enable_echo_cancel.sh --remove
#
# It restarts the PipeWire audio server: music pauses for a moment.
set -euo pipefail
CONF="$HOME/.config/pipewire/pipewire.conf.d/99-nova-clean-mic.conf"

if [[ "${1:-}" == "--remove" ]]; then
    rm -f "$CONF"
    systemctl --user restart pipewire pipewire-pulse wireplumber
    echo "Removed. Audio is back to the plain speakers and microphone."
    exit 0
fi

MIC=$(pactl list short sources | awk '$2 ~ /^alsa_input\./ {print $2; exit}')
SPK=$(pactl list short sinks   | awk '$2 ~ /^alsa_output\./ {print $2; exit}')
[[ -n "$MIC" && -n "$SPK" ]] || { echo "Could not find the built-in microphone/speakers." >&2; exit 1; }

mkdir -p "$(dirname "$CONF")"
cat > "$CONF" <<CONF_EOF
# NOVA Clean Mic: the built-in microphone with WebRTC echo cancellation (against what the speakers play), noise suppression, a high-pass filter and
# automatic level control. Written by tools/enable_echo_cancel.sh; delete this file (or run it with --remove) to undo.
context.modules = [
    { name = libpipewire-module-echo-cancel
      args = {
          library.name = aec/libspa-aec-webrtc
          monitor.mode = false
          aec.args = {
              webrtc.noise_suppression = true
              webrtc.high_pass_filter  = true
              webrtc.gain_control      = true
              webrtc.extended_filter   = true
              webrtc.voice_detection   = true
          }
          capture.props  = { node.name = "nova_clean_mic.capture", node.passive = true, target.object = "$MIC" }
          source.props   = { node.name = "nova_clean_mic", node.description = "NOVA Clean Mic" }
          sink.props     = { node.name = "nova_echo_sink", node.description = "NOVA Echo Cancel Speaker" }
          playback.props = { node.name = "nova_echo_sink.playback", node.passive = true, target.object = "$SPK" }
      }
    }
]
CONF_EOF

systemctl --user restart pipewire pipewire-pulse wireplumber
for _ in $(seq 1 20); do pactl list short sinks 2>/dev/null | grep -q nova_echo_sink && break; sleep 0.5; done
pactl set-default-sink nova_echo_sink
# streams that are already playing (the song) move across too, or they would keep bypassing the canceller
pactl list short sink-inputs | awk '{print $1}' | while read -r id; do pactl move-sink-input "$id" nova_echo_sink 2>/dev/null || true; done
echo "Done. Speakers now go through the echo canceller; Nova listens on NOVA Clean Mic. Restart Nova to pick it up."
