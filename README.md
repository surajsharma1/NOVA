# NOVA

Local-first personal command center for Kubuntu/Linux. No cloud, no accounts, never runs as root.

Native PySide6 window hosting a Next.js UI (static export, served from local files over a private
`nova://` scheme). Python core + SQLite (`~/.local/share/nova/nova.db`, owner-only permissions).

## Web demo (read this first)

A static, in-browser edition of the UI runs at https://nova-desktop-ai-demo.embarko.app with **sample data only**. It is a showcase: nothing is
installed, nothing is uploaded, and your input stays in your browser's local storage. The real NOVA is a **Linux desktop app**. Features that
need the operating system run only there: the microphone and "Hey Nova" wake word, screen and meeting recording, Docker, the encrypted vault on
disk (CryFS-free, AES-256), real Gmail / Calendar / Drive over your own OAuth app, system volume, window control and the system tray.

Build the demo yourself (from `web/`): `NEXT_PUBLIC_WEB_EDITION=1 pnpm run build` writes the static site to `web/out-web/`. The mock engine
lives in `web/lib/web/` and is switched on only by that variable, so the desktop build never includes it.

**Requirements for the desktop app:** Linux (developed on Kubuntu/openSUSE with KDE Plasma), Python 3.11+, Node 20+ with pnpm or npm, a
Secret Service / KWallet keyring for API keys, and optionally Docker. It never runs as root.

**Before you make a fork public:** this repo ships no keys. Your own OAuth client id/secret, API keys and the database stay on your machine
(keyring, `~/.local/share/nova/`). Do not commit `.env` files or `models/`.

## Running NOVA on any laptop (no big local model needed)

NOVA has two interchangeable "brains". You only need one, and the app is fully usable with either:

| Setup | Needs | Good for |
|---|---|---|
| **Cloud brain** (recommended) | A free API key from Groq, Gemini, OpenRouter, Cerebras or Mistral, pasted once in Assistant → Setup | Any laptop, even 4 GB RAM and no GPU. Only the *text* of a question is sent, never your files. |
| **Local brain** (optional) | 8 GB+ RAM, 4+ CPU cores and the small tool-calling model in `models/nova-functiongemma-v5-ct2` (~270 MB) | Everyday commands on your own machine, offline. Open-ended questions still use a provider. |
| **Fully offline** | [Ollama](https://ollama.com) on your laptop; in Setup pick "Custom / local (OpenAI-compatible)" with `http://localhost:11434/v1` | No cloud at all. Choose a model your laptop can run. |

The model files are not in this repository (they are large). A fresh clone has none of them, and that is fine: NOVA detects that and uses the cloud brain.
Run **`./start.sh --check`** and it looks at your CPU and memory (it changes nothing and sends nothing) and tells you which setup to use and where to get a free key.

## Run

    ./start.sh            # first run creates .venv, installs deps and builds the UI (needs node + pnpm/npm once)
    ./start.sh --dev      # Next.js hot-reload

A second launch just raises the running window. Closing the window hides NOVA to the tray
(tray menu: Open / Quit). If no system tray exists, closing quits.

## Hey Nova (voice assistant)

**Only what is needed runs.** While nobody is talking to her, the only thing running is the small wake-word detector (with the microphone, when "Always listen" is on). The
speech models, her voice, the Nova model and the translator load when she is called, and are all released when the conversation ends ("Nova close", Esc, or 2 minutes of
silence), or about 30 s after a false wake-up. The floating window and its results tab are loaded only while she is on screen. NOVA's own window is freed 5 s after it is hidden to
the tray (it loads again in about 2 s and stays unlocked), and is not loaded at all when NOVA starts in the tray. A question the AI cannot answer opens the web results in her window;
a link you click there opens in your own browser (nothing opens without a click).

**On demand (default).** The microphone and speech models are idle until you ask, so TV, music and other people can never start her and the CPU stays quiet.
Press **Meta+Space** or **Ctrl+Alt+Space** (install them once with `tools/install_wake_shortcut.sh`), or choose **Talk to Nova** in the tray menu, and start talking: no "Hey Nova" needed.
The microphone is released again after 30 s of silence (`NOVA_IDLE_CLOSE_S=<seconds>` to change it), or when you say "Nova close" or press Esc.
To go back to the old always-listening behaviour tick **Always listen for "Hey Nova"** in the tray menu (or start with `NOVA_LISTEN=always`; `NOVA_LISTEN=manual` forces on-demand).
The sections below describe what she does once awake, and the always-listening mode.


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

**Everything in NOVA, by voice or typing.** The Assistant page has a **Nova** tab: type (or dictate) the same things you can say, and she uses the same brain and the same safety rules. She can
read, search, reply to, send, draft, archive, trash and star Gmail; list/read/create/edit/pin/delete notes; list and start projects; list containers, read their logs, start/stop/restart them;
list and run workflows; start, pause, stop and add notes to a meeting and summarise the last one; control NOVA's own music player; show space and cleanups; read and change a few safe settings
(theme, performance, speech language); list, create and delete calendar events and tasks; find contacts; and open any section ("open the notes section"). Anything that sends, deletes, stops
or runs something is read back and waits for a spoken or clicked **yes**; saving a draft and archiving mail (both undoable) do not. Text she reads from outside (an email, a note, a log) is
treated as data: after reading it she asks before changing anything. Every one of these tools refuses while NOVA is locked. The *Call helper* tab is the old meeting question-answering chat.

**Her voice.** She always answers in English, in a female voice (Settings → Voice: pick one and it changes on her next sentence; ▶ plays a sample). She understands English and Hindi.

**Mail.** The Mail page is a full Gmail client: labels, search with Gmail operators, conversation view, safe HTML (remote images blocked until you allow them), attachments, reply/reply-all/forward,
drafts with autosave, signatures, bulk actions and undo. Signing in again is needed once after an update that adds permissions.

**Her model.** Nova's own fine-tuned FunctionGemma (CPU, int8, `models/nova-functiongemma-*-ct2`) picks the tool; the AI provider answers open questions. Its prompt does not list the tools (the CPU
engine garbles Gemma prompts over 512 tokens), so adding a tool means regenerating the data (`tools/functiongemma/gen_dataset.py`), retraining (`train.py --base <last model>`; GPU environment
in `~/.venvs/nova-train`), evaluating (`eval.py`), exporting (`export_ct2.sh`) and pointing `assistant/gemma.py` at it. Until then NOVA sees the fingerprint mismatch and uses the AI provider.

**Staying open.** Once Nova is woken ("Hey Nova", or the keyboard shortcut) she stays open until you tell her to close (or 2 minutes pass in silence), and she
does as many tasks as you give her. While she is open **everything you say is input** — no "Hey Nova" needed, "Nova, …" works too, and nothing is filtered out as
"room noise" or "side-talk", because among other people there is always other speech and such a filter only ever discards your own request. (Only a lone filler sound
such as "uh" or "hmm" is ignored.) If you speak while she is talking she stops and takes what you said as the next input. "Thanks" and "never mind" do not close her.
Because she listens to everything while open, other people's speech near the microphone can also be answered: close her ("Nova close") when you are done. The microphone
noise filter can be switched off with `NOVA_MIC_DENOISE=0`.

**Closing her.** Say "Nova close", "close yourself", "close the assistant", "goodbye", "that's all" or "go away"; press the mic button or Esc (anything she was still
working out is dropped, so it never pops open again); or cut her off and say "stop" / "quiet" / "enough". The window never closes while she is thinking or speaking,
and a page shown in it stays open until you close her. After 2 minutes of silence she closes by herself (`NOVA_IDLE_CLOSE_S=<seconds>` changes that). A confident "Nova close" closes her at once, without waiting for the big speech model.

**Hearing accurately.** The accurate speech model starts loading the moment she is called, and a request the quick model was unsure of waits for it (up to 12 s)
rather than being answered from a bad guess. If the request is still unintelligible she says "Sorry, I didn't catch that" and listens again (twice at most, then she
stays quiet instead of looping); she never answers a question she invented. Commands she already understands by rule ("open Chrome", "sleep", "volume 30") skip all of this.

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

### Calling Nova from across the room, over music, and in Hindi

- **Just "Nova".** "Hey" is optional: the detector fires on her name alone, anywhere in a sentence ("play the next song, Nova"). Since the voice detector
  opens a sentence late under noise and the noise filter eats its first word, her name is also listened for in the raw microphone stream, all the time
  (`RollingSpotter`: nothing runs in a silent room, and only a short window is checked every 0.6 s while something speech-like is heard).
- **Far away.** The detector opens on a fainter voice (`VAD_ON`), a lone "Nova" (0.25 s of speech) counts, and when the echo-cancelling "NOVA Clean Mic"
  exists Nova listens on it (WebRTC noise suppression and automatic gain) instead of the bare microphone.
- **Over music.** Your laptop's speakers are in the microphone too. Run `tools/enable_echo_cancel.sh` once: it routes the speakers through PipeWire's
  echo canceller so the song is subtracted from what Nova hears (`--remove` undoes it; it restarts the audio server, so music pauses for a moment). The log
  says at start-up whether the song is being cancelled.
- **Hindi.** Speak Hindi and Nova translates it to English before acting (Whisper writes it in Devanagari, `assistant/translate.py` translates it, fully
  offline: `.venv/bin/python tools/fetch_translate_model.py`, 600 MB, once). She always answers in English until you say **"speak in Hindi"**; then every
  reply is translated and read by a Hindi voice (`hi_IN-priyamvada-medium`, same folder as the English voice) until you say **"speak English"**.

### Wake word and power use

A tiny detector (`assistant/kws.py`, about 25 ms per utterance) listens for "Hey Nova"; Whisper only runs when it fires, so ordinary speech, music and
video cost almost nothing. Without its weights (`~/.local/share/nova/models/wake/hey_nova.npz`) Nova falls back to transcribing everything, which is
the expensive mode. The log line `wake gate: keyword model (...)` at start-up tells you which one is active.

Train it on **your own voice and microphone** by recording yourself saying "Hey Nova" 15-30 times (any format ffmpeg reads, one phrase every second or so),
then, from the repo root (about 35 minutes, mostly one-off speech synthesis; run it niced):

    PYTHONPATH=. nice -n 19 .venv/bin/python tools/wake/build_dataset.py /tmp/nova-wake --personal "my-recording.mp3"
    PYTHONPATH=. .venv/bin/python tools/wake/train.py /tmp/nova-wake

Every fourth phrase is held out so the report shows how well *your* voice is recognised. Restart Nova afterwards. Re-run it with a new recording whenever you change
microphone or room. The big model (`large-v3-turbo`, about 1.5 GB) is loaded the first time a request needs it and released after 5 minutes unused
(`NOVA_STT_IDLE_UNLOAD_S`, `0` = keep it); Whisper uses at most 4 threads (`NOVA_STT_THREADS`).

## What the assistant can do with your accounts and notes

"What's on my calendar tomorrow", "when is my next meeting", "any new email", "what are my tasks", "add a task to call the plumber", "remember that the
wifi password is on the fridge", "what did I note about the dentist", "remind me in ten minutes to call mom" (shown and spoken when due), "where is the Save
button", "what's on my screen". Requests the rules don't catch ("am I free this afternoon") are understood by meaning with a small local model; only harmless
read-only requests are ever routed that way. Several commands in one breath ("open Firefox and turn the volume down") run in order, and an app launch starts
as soon as it is certain, while you are still speaking. Notes are found by meaning (local embeddings). The voice is Kokoro when its model is installed
(Piper otherwise; `NOVA_VOICE=piper` forces Piper). Reading the screen needs Tesseract: `sudo zypper install tesseract-ocr tesseract-ocr-traineddata-english`.
Models live in `~/.local/share/nova/models/` (`embed/all-MiniLM-L6-v2`, `voice/kokoro-multi-lang-v1_0`).

## Modules

- **Home** — pinned projects, quick-run workflows, Docker summary, latest notes, New note / Start meeting.
- **Mail** — Gmail and Outlook inside NOVA through their official APIs (no browser window laid over the app). Opt-in: sign in with Google or Microsoft
  (your own app registration; one-time setup shown on the page). Mail is shown as plain text only. Tokens live in the desktop keyring.
- **Workspace** — Calendar, Tasks, Files (Google Drive / OneDrive), Contacts and Google Docs & Sheets, for Google and Microsoft accounts, through the same sign-in as
  Mail. Download files to ~/Downloads, add or delete events, tick off tasks, read and append to a Doc, read and write a Sheet range. After upgrading, the page asks
  you to sign in once more so NOVA can be given the new permissions.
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
- **Wake Nova by key** — `tools/install_wake_shortcut.sh` (KDE) binds **Meta+Space** and **Ctrl+Alt+Space** to "listen to me now": Nova opens and takes one
  command with no "Hey Nova" (`start.sh --wake`; `tools/install_wake_shortcut.sh --remove` undoes it).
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
`web/` (Next.js UI) · `tests/`.

## One-time: install the admin helper (for system cleanups)

    sudo ./helper/install.sh

Installs `/usr/lib/nova/nova-helper` (root-owned) and a polkit policy. NOVA then asks for your password
through the normal KDE dialog when you scan/clean system items. The helper accepts only fixed action names
(no paths, no shell, symlinks never followed). Re-run the script after changing `helper/nova-helper`.
NOVA never runs a user-writable file as root.


## Using the interface
See [docs/GUIDE.md](docs/GUIDE.md) for a full tour of the dock, windows, apps, backgrounds and shortcuts.
