# NOVA

Local-first personal command center for Kubuntu/Linux. No cloud, no accounts, never runs as root.

Native PySide6 window hosting a Next.js UI (static export, served from local files over a private
`nova://` scheme). Python core + SQLite (`~/.local/share/nova/nova.db`, owner-only permissions).

## Run

    ./start.sh            # first run creates .venv, installs deps and builds the UI (needs node + pnpm/npm once)
    ./start.sh --dev      # Next.js hot-reload
    ./start.sh --qml      # legacy QML UI (to be removed)

A second launch just raises the running window. Closing the window hides NOVA to the tray
(tray menu: Open / Quit). If no system tray exists, closing quits.

## Hey Nova (voice assistant)

NOVA listens for **"Hey Nova"** while it runs (local speech-to-text, nothing is uploaded). A small floating window appears like
Siri, answers, and disappears. Say **"Hey Nova, open Nova"** to bring the main window up, or "open Firefox", "volume 30",
"lock the screen", "shut down" (asks to confirm)… Switch listening off/on in the tray menu, or start with `--no-assistant`.
Make it available without doing anything: `.venv/bin/python -m assistant --autostart on` (NOVA then starts in the tray at login).
**Talking over her.** If something starts over Nova while she is speaking she freezes instantly (no echo), checks what was said, and only if you said her name
("Nova stop", "Hey Nova …") does she stop for good; any other conversation or noise and she carries on from the same word. The mic button and Esc stop her at
once. After being cut off, a bare "stop" means "stop talking", not "pause the music".

**Search, music, tabs and typing.** "Search for X" shows the results in a browser tab inside the floating conversation window (it grows to fit; close it with ✕).
Apps and sites ("open Spotify", "go to github.com", "open a new tab") open in Chrome. "Play X" (or "play X on YouTube Music") opens the top result on Spotify or
YouTube Music in Chrome. "Search for X and open the first result" opens the top link. "Type hello in Kate", "open Konsole and type ls and press Enter",
"press control T" type and press keys in any app, using the one-time keyboard permission (`python -m assistant --grant-keyboard`). Administrator rights for system
jobs ("run zypper refresh as administrator") go through the system's own password window; "…in Konsole" shows the command in a Konsole window.

**What asks first.** Your own instructions run at once. Shutdown, restart, sleep, hibernate and log out always ask for a spoken yes. If the AI has just read a web
page or file and then wants to change something on its own, it asks first too, so a page can never make Nova run a command.

**Working with your computer.** Quick rules answer the common things instantly and offline: "what apps are open", "switch to Chrome", "how much disk space
do I have", "what's using my CPU", "run the command uptime". Anything more open-ended goes to the AI agent, which chains tools (open windows, disk and
folder sizes, find files, top processes, open apps/files, volume, media…) and answers in a sentence or two. The agent can never change anything by
itself: running a command, moving a file to the Trash or clearing caches is read back to you and only happens after a spoken "yes". Commands run
without a shell and never with sudo; keys, passwords and NOVA's own data are off-limits (the same protections as the Storage page).

**Greetings.** Any greeting with her name wakes her — "Hey Nova", "Hello Nova", "Hi Nova", "Good morning Nova", "Namaste Nova"… — and the chat opens with a
greeting for the time of day and an offer to help ("Good evening. How can I help you today?"), spoken and shown, then she listens. "Good night Nova" says goodbye.

**Messaging.** "Hey Nova, open Teams and message Tarun" (or "message Tarun saying I'll be late"): Nova finds Tarun in
`~/.local/share/nova/contacts.txt` (create it with `python -m assistant --contacts`; one person per line, `Tarun = tarun@yourcompany.com`), asks what to
say, reads it back and waits for a spoken **yes**. Then it opens the Teams chat with the text already in the box and, only if Teams is verified to be the
front window, presses Enter. For that last step run `python -m assistant --grant-keyboard` once (the desktop asks permission; Nova can only ever press Enter).
Without that permission, or if anything is in doubt, the chat is left open with the message ready and Nova tells you to press Enter.
The window is a slim gradient bar at the top-right like Siri (orb · what you said · mic) that grows into one box for the answer and shows only the current exchange; press `/` while it has focus to reveal a typing box.
Stand-alone testing: `./start-assistant.sh` (see `python -m assistant --help`).
Speech recognition and Nova's voice are both local. `small.en` listens all the time and decides whether you spoke to Nova (it found "Hey Nova" in
24 of 24 test clips; `base.en` missed 2). `medium.en` is preloaded in the background and transcribes the request whenever `small.en` was unsure (set
`NOVA_STT_ALWAYS_REFINE=1` to always use it, trading speed for accuracy). Piper speaks the answers with the high-quality voice. To teach Nova names she has never heard (people,
projects) put them one per line in `~/.local/share/nova/vocabulary.txt`. Swap models with `NOVA_STT_MODEL` / `NOVA_STT_FAST_MODEL`. Everything Nova hears and does is logged to `~/.local/share/nova/assistant.log`.

## Modules

- **Home** — pinned projects, quick-run workflows, Docker summary, latest notes, New note / Start meeting.
- **Notes** — search, pin, delete (confirm), autosave 500 ms after you stop typing.
- **Projects** — folder, editor, terminal commands, ports. *Start* opens the editor, one terminal per
  command in the folder, and warns about ports already in use.
- **Docker** — containers grouped by Compose project with live CPU/memory; start, stop, restart, pause, **kill**,
  remove (force when running), logs (live, filterable), details (ports, mounts, networks; env *names* only), a shell in
  your terminal; images with usage and remove; one-click cleanup of stopped containers / unused images. Runs the
  `docker` CLI as you. Volumes are never removed from here.
- **Workflows** — a to-do list NOVA does for you with one click. Made for non-technical use: ready-made recipes, a
  form-based step builder (no code), a plain-language "what will happen" preview, a readable run log with Stop.
  Steps: open a website / folder, start one of your projects, wait N seconds, wait until your app is ready (port),
  create a note, run a program (advanced). "Advanced: edit as code" is still available. Steps are validated before
  anything runs.
- **Web Apps** — any website as an app inside NOVA: Gmail, Outlook, YouTube, Instagram and a Browser tab are there from the start; add your own with its
  address. Each app keeps its own saved login in a private session (`~/.local/share/nova/webapps/<id>`, owner-only); an app can only browse its own site (and
  its sign-in sites), links to other sites open in your normal browser, and camera/microphone/location are always refused. Removing an app deletes its saved
  login. Locking NOVA hides every tab. Google may refuse to sign in inside an embedded browser; if so use *Open in browser*. Voice: "open YouTube", "open Gmail
  in NOVA", "add a web app called Notion with notion.so", "write an email to Tarun saying …" (opens a filled-in Gmail/Outlook draft for you to review and send).
- **Meeting** — start/pause/resume/stop timer, timestamped notes, saved sessions. Audio recording is a
  marked stub (`core/meeting.py`, `AudioRecorder`).
- **Screen recording** (Meeting page) — KDE's picker lets you choose a whole screen or one window; audio: none / mic /
  system sound / both (per recording, off by default). Capture runs in a separate helper process
  (`capture/nova_capture.py`: xdg-desktop-portal → PipeWire → GStreamer VP8) so it can never freeze NOVA; audio is
  recorded with ffmpeg and muxed in when you stop (no re-encoding). Saved to `<Title> <date>.webm` in your recordings folder
  (default `~/Videos/Meeting`; change it in Settings → Recordings folder). "Remember my screen" asks the desktop to remember
  the screen you picked, so the next recording starts without the picker. If this computer can't capture the screen yet
  (e.g. the GStreamer Python bindings are missing), the recorder says so and installs the missing packages in one click
  (Settings → Required programs → screen capture);
  raw parts stay in `.parts/` (NOVA never deletes files). Needs system GStreamer (`gstreamer1.0-pipewire`,
  `gstreamer1.0-plugins-good`, already part of a normal KDE install).
- **Meeting automation** — optional agenda/context and "notes to keep at hand" before you start. When you
  stop, NOVA automatically creates a note titled exactly like the meeting (all timestamped notes, agenda, AI Q&A)
  and writes `~/Videos/Meeting/<Title> <date>.md` next to `<Title> <date>.webm`. No manual export.
- **Assistant** — chat with OpenRouter / Gemini / Groq / Mistral / Cerebras / any OpenAI-compatible or local
  (Ollama) endpoint; keys live in KDE Wallet (private-file fallback). Adding a key checks it and **picks the model
  automatically** (shown, with the full list to browse and override; replaced automatically if a model disappears). Dictate with the mic, or "Listen to the call"
  (system sound = Them, optional mic = Me): questions from "Them" are **answered automatically** — no button — with short,
  professional, speakable answers (Settings → Answers: on/off, speed Instant/Fast/Careful, Brief/Detailed, text size).
  The answer appears in the Assistant, beside the timer on the Meeting page, and in the floating pill. Speech segments go to your
  speech-to-text provider (Groq Whisper by default). Only *speech* is uploaded: a local Silero VAD (onnxruntime, model fetched
  once by `start.sh` / `tools/fetch_vad_model.py`) needs 150 ms of real speech to open a segment and ignores noise, music,
  keyboards and silence (falls back to a simpler detector without the model). Your microphone is also cleaned first
  (high-pass + noise suppression; RNNoise if `~/.local/share/nova/models/rnnoise.rnnn` exists). Questions from "Them" are
  detected and highlighted in the live transcript.
- **Hidden from capture** — on KDE, NOVA's windows are excluded from screen sharing/recording and the pill is kept
  on top (a constant KWin script; Settings → Privacy in meetings). Switching it off takes effect immediately: a second
  constant script hands every open NOVA window back to normal, no restart needed.
- **Floating pill** — always-on-top panel shown during meetings: timer, Pause, Stop (two clicks), `+ Note`, a Notes
  list of what you wrote, and the AI chat (same conversation as the Assistant page, with what it can see; drag its
  bottom-right corner to any size, A−/A+ for text size, Auto-answer switch); also
  `start.sh --quick-note` (bind it to a KDE shortcut) for a timestamped note, or a normal note when idle.
- **Keyboard** — Ctrl+K palette, `?` help, Ctrl+1..6 pages, Ctrl+N new, Ctrl+F search, Ctrl+S save,
  Ctrl+Enter save & run, Delete removes the selected item (with confirm).
- **Export** — meetings (with video positions) and all notes to Markdown in `~/Documents/NOVA Exports`.
- **Music** — shows what Elisa (MPRIS) is playing with a live visualizer driven by the real audio output
  (ffmpeg → FFT, only while the page is open and playing; simulated animation if capture is unavailable).
  Styles: bars / wave / orb / rings / vinyl; colours from album art or custom; sensitivity, smoothing, density,
  glow, mirror. Play/pause/next/prev/seek/volume/shuffle/repeat. NOVA's own player ("My folder") registers as a standard
  MPRIS player (`core/mpris.py`), so the media keys and the buttons of **Bluetooth** headsets, speakers and car kits
  control it; Settings → Bluetooth control shows the connected devices and can start BlueZ's `mpris-proxy` so the
  device also shows the song and progress.
- **Storage** (the `storage` script, now built in) — drive gauges found from the mounted drives, per-category sizes,
  preview (dry run), clean, emergency cleanup, drive health (Btrfs allocation/errors/scrub, SMART), a folder-size
  browser and a largest-files search, with delete to the Trash or permanently (home and data drives only; keys,
  passwords and NOVA's data are protected). Only cleanups that fit this computer are offered (zypper, snapper, apt,
  snap, Docker, Flatpak, npm/pnpm…). User-level items run as you; system items (package caches, old kernels, snapshot
  retention, journal, crash/old logs, snap, Docker cache) run through a root-owned helper with a fixed action list via
  `pkexec`. After updating NOVA run `sudo ./helper/install.sh` once to refresh the installed helper.
- **Private vault** (CryFS, managed by NOVA itself - no shell script) — hidden: on the Home page type `priti` or hold
  `I`+`L`+`U`. Password dialog → mount; then an in-app file browser (browse, preview text/images, open in another app,
  new folder, rename; no delete). States: locked / unlocking / unlocked / locking / error, always read from the real mount
  table, so a vault already mounted when NOVA starts is picked up and an unmount done outside NOVA is noticed.
  **Lock is never forced**: if programs still use the vault NOVA names them and stays unlocked; it only says "locked"
  after the mount has really gone. The password goes only to cryfs's stdin. Works with an existing vault only (never
  creates one). Locations are set in Settings → Private vault (default `~/Documents/.private` → `~/Private`).
  Needs `cryfs` + FUSE (`sudo apt install cryfs` / `sudo zypper install cryfs`). Runs as you, not root.
- **Settings** — editor and terminal commands, "start in tray on login"
  (writes/removes `~/.config/autostart/nova.desktop`).

## Security model

- Runs as your normal user. Commands that escalate privileges (`sudo`, `su`, `pkexec`, `doas`...) are refused
  (best-effort check). Processes are started from argument lists, never through a shell.
- The web page can only call a fixed list of Python methods (`core/api.py`) with type-checked arguments.
- All non-local network requests are blocked (request interceptor + CSP); permissions, popups and
  navigation away from the app are denied; the browser profile stores nothing on disk.
- NOVA never deletes files. "Delete" only removes entries from its own database.

## Develop

    .venv/bin/python -m pytest        # backend tests (no windows are opened)
    cd web && pnpm build              # typecheck + static export to web/out

Layout: `main.py` (entry) · `webshell.py` (window/security) · `tray.py` · `instance.py` · `core/` (logic) ·
`web/` (Next.js UI) · `ui/` (legacy QML) · `tests/`.

## One-time: install the admin helper (for system cleanups)

    sudo ./helper/install.sh

Installs `/usr/lib/nova/nova-helper` (root-owned) and a polkit policy. NOVA then asks for your password
through the normal KDE dialog when you scan/clean system items. The helper accepts only fixed action names
(no paths, no shell, symlinks never followed). Re-run the script after changing `helper/nova-helper`.
NOVA never runs a user-writable file as root.


## Using the interface
See [docs/GUIDE.md](docs/GUIDE.md) for a full tour of the dock, windows, apps, backgrounds and shortcuts.
