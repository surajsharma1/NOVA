#!/usr/bin/env bash
# Start the NOVA voice assistant: floating "Nova" window on top of everything + always listening for "Hey Nova".
#   ./start-assistant.sh            floating window + voice
#   ./start-assistant.sh --text     terminal only, type commands
#   ./start-assistant.sh --dry-run  terminal only, show what would be understood (runs nothing)
# Launching it again while it runs just brings the window back. Quit with the ✕ on the window or Ctrl+C.
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")"

if [ -d .venv ] && ! .venv/bin/python -m pip --version >/dev/null 2>&1; then
    echo "[nova] virtualenv is broken; rebuilding..."; rm -rf .venv
fi
[ -x .venv/bin/python ] || { echo "[nova] creating virtualenv..."; python3 -m venv .venv; }
STAMP=.venv/.req-stamp
if [ ! -f "$STAMP" ] || [ requirements.txt -nt "$STAMP" ]; then
    echo "[nova] installing Python dependencies (first run downloads the local speech model too, ~150 MB)..."
    .venv/bin/pip install -q --upgrade pip
    .venv/bin/pip install -q -r requirements.txt
    touch "$STAMP"
fi
# Voice-activity model (2 MB, hash-checked); the assistant falls back to a basic detector without it.
if [ ! -f "${XDG_DATA_HOME:-$HOME/.local/share}/nova/models/silero_vad.onnx" ]; then
    .venv/bin/python tools/fetch_vad_model.py >/dev/null 2>&1 || echo "[nova] note: using the basic voice detector"
fi

# Nova's offline voice for spoken answers (Piper, ~63 MB, checked against pinned hashes). Optional: without it answers are text only.
if [ ! -f "${XDG_DATA_HOME:-$HOME/.local/share}/nova/models/voice/en_US-lessac-medium.onnx" ]; then
    echo "[nova] downloading Nova's voice (~63 MB, once)..."
    .venv/bin/python tools/fetch_voice_model.py >/dev/null 2>&1 || echo "[nova] note: could not fetch the voice; answers will be text only"
fi

# Turn the AI on: questions go to the provider set up in Assistant → Setup (only the TEXT of what you said is sent). Use NOVA_LOCAL_ONLY=1 for web-search-only.
export NOVA_LOCAL_ONLY="${NOVA_LOCAL_ONLY:-0}"

case "${1:-}" in
    --text)    shift; exec .venv/bin/python -m assistant "$@" ;;
    --dry-run) exec .venv/bin/python -m assistant --dry-run ;;
    *)         exec .venv/bin/python -m assistant --gui "$@" ;;
esac
