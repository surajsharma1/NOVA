#!/usr/bin/env bash
# NOVA launcher: sets up Python venv + web UI build on first run, then starts the app.
#   ./start.sh          run the app
#   ./start.sh --dev    run with Next.js hot-reload (needs node + pnpm/npm)
#   ./start.sh --no-login   skip the lock screen for this launch only (for demos; nothing is saved)
#   ./start.sh --check      look at this computer and say which AI setup suits it (changes nothing)
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")"

if [ "${1:-}" = "--check" ]; then
    exec "$(command -v python3)" tools/doctor.py
fi

ARGS=()
for a in "$@"; do
    if [ "$a" = "--no-login" ]; then export NOVA_SKIP_LOGIN=1; else ARGS+=("$a"); fi
done
set -- "${ARGS[@]+"${ARGS[@]}"}"

# A venv copied from another machine, or left behind by a Python upgrade, has no working pip: rebuild it (it only holds
# downloaded packages, never your data).
if [ -d .venv ] && ! .venv/bin/python -m pip --version >/dev/null 2>&1; then
    echo "[nova] virtualenv is broken or from another Python version; rebuilding..."
    rm -rf .venv
fi
if [ ! -x .venv/bin/python ]; then
    echo "[nova] creating virtualenv..."
    python3 -m venv .venv
fi
STAMP=.venv/.req-stamp
if [ ! -f "$STAMP" ] || [ requirements.txt -nt "$STAMP" ]; then
    echo "[nova] installing Python dependencies..."
    .venv/bin/pip install -q --upgrade pip
    .venv/bin/pip install -q -r requirements.txt
    touch "$STAMP"
fi

# Speech/noise detector model for "Listen to the call" (2 MB, checked against a pinned hash). Optional: listening
# falls back to a simpler detector if this cannot be downloaded.
if [ ! -f "${XDG_DATA_HOME:-$HOME/.local/share}/nova/models/silero_vad.onnx" ]; then
    .venv/bin/python tools/fetch_vad_model.py >/dev/null 2>&1 || echo "[nova] note: could not fetch the voice-detection model; using the basic detector"
fi

# Nova's offline voice for spoken answers (Piper, ~63 MB, checked against pinned hashes). Optional: without it answers are text only.
if [ ! -f "${XDG_DATA_HOME:-$HOME/.local/share}/nova/models/voice/en_US-lessac-medium.onnx" ]; then
    echo "[nova] downloading Nova's voice (~63 MB, once)..."
    .venv/bin/python tools/fetch_voice_model.py >/dev/null 2>&1 || echo "[nova] note: could not fetch the voice; answers will be text only"
fi

# The small on-device model is optional: without models/nova-functiongemma-v5-ct2 NOVA uses the AI provider from Assistant → Setup.
if [ ! -f "${NOVA_GEMMA_DIR:-models/nova-functiongemma-v5-ct2}/model.bin" ]; then
    echo "[nova] note: no on-device model installed; NOVA will use the AI provider you set up in Assistant -> Setup (free keys: run ./start.sh --check)"
fi

# Turn the AI on: questions go to the provider set up in Assistant → Setup (only the TEXT of what you said is sent). Use NOVA_LOCAL_ONLY=1 for web-search-only.
export NOVA_LOCAL_ONLY="${NOVA_LOCAL_ONLY:-0}"


# --- web UI (Next.js static export in web/out) ---
if command -v pnpm >/dev/null; then PM=pnpm; elif command -v npm >/dev/null; then PM=npm; else PM=""; fi
need_build() {
    [ ! -f web/out/index.html ] && return 0
    [ -n "$(find web/app web/components web/lib web/public web/package.json web/next.config.ts \
        -newer web/out/index.html -type f -print -quit 2>/dev/null)" ]
}
if [ "${1:-}" = "--dev" ]; then
    [ -n "$PM" ] || { echo "[nova] node + pnpm/npm required for --dev"; exit 1; }
    [ -d web/node_modules ] || (cd web && $PM install)
    (cd web && $PM run dev) & DEV_PID=$!
    trap 'kill $DEV_PID 2>/dev/null' EXIT
    sleep 4
    NOVA_DEV_URL=http://127.0.0.1:3000 .venv/bin/python main.py
    exit $?
fi
if need_build; then
    [ -n "$PM" ] || { echo "[nova] web UI not built and node/pnpm/npm not found"; exit 1; }
    echo "[nova] building web UI..."
    (cd web && { [ -d node_modules ] || $PM install; } && $PM run build)
fi

# Launcher/dock icon is NOT installed automatically; run tools/install_desktop.sh when you want it (to remove: tools/install_desktop.sh --remove).
exec .venv/bin/python main.py "$@"
