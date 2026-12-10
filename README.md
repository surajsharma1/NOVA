<div align="center">

<img src="resources/icons/256.png" alt="NOVA logo" width="120" height="120">

# NOVA

**Your private AI assistant for Linux, built for developers and engineers.**
Search the web, read and answer your email, take notes, run automations, manage Docker and talk to your computer, all from one calm window.

[**▶ Try the live demo**](https://nova-desktop-ai-demo.embarko.app) &nbsp;·&nbsp; [Get started](#-get-started-in-3-minutes) &nbsp;·&nbsp; [What it can do](#-what-nova-does-for-you) &nbsp;·&nbsp; [Works on any laptop](#-works-on-any-laptop)

![Linux](https://img.shields.io/badge/Linux-desktop-1f2937?logo=linux&logoColor=white)
![Python](https://img.shields.io/badge/Python-3-3776ab?logo=python&logoColor=white)
![Next.js](https://img.shields.io/badge/UI-Next.js-000000?logo=nextdotjs&logoColor=white)
![Private](https://img.shields.io/badge/data-stays%20on%20your%20computer-2ea44f)

<img src="docs/screenshots/home.jpg" alt="NOVA home screen" width="860">

</div>

## ✨ What is NOVA?

NOVA is a desktop app that turns the busy parts of a developer's day into one sentence. Say **"Hey Nova"** or type, and it does the task: it doesn't just describe it.

- 🔎 **"What does this error mean?"** → it searches the web and shows you the results.
- ✉️ **"Reply to Elena saying I'll check tomorrow."** → it reads the thread, writes an accurate reply to the right person, and sends it only after you say *yes*.
- 🐳 **"Is anything running in Docker?"** → containers, logs and restarts without opening a terminal.
- ⚙️ **"Start my coding session."** → opens your editor, terminals and dev server in one click.

Everything runs on **your** computer. Your notes, meetings, files and settings are not uploaded anywhere. Only the *text* of a question you ask goes to the AI service you chose.

> **No setup to try it.** The [live demo](https://nova-desktop-ai-demo.embarko.app) runs in your browser with sample data. Press **▶ Guide** for a two-minute tour.

## 🧰 What NOVA does for you

| | |
|---|---|
| **🗣 Talk or type** | Say "Hey Nova" (or press Meta+Space) and ask. It answers out loud and on screen, and does the task. |
| **🔎 Web search** | Ask any question; NOVA opens the results and can read the answer to you. |
| **✉️ Email that saves time** | Read and summarise Gmail, search it, and draft replies to the right person. Nothing is sent until you confirm. |
| **⚙️ Automations** | Build one-click **workflows** (start a project, open sites, create notes, run commands) and trigger them by voice. |
| **🐳 Docker** | Live CPU and memory, logs, start/stop/restart, shells, and cleanup. |
| **🗓 Workspace** | Calendar (month, week, day, agenda), tasks, Drive-style files, contacts, Docs and Sheets for Google and Microsoft accounts. |
| **🎙 Meetings** | Record the screen and sound, take timestamped notes, get a live transcript and suggested answers. |
| **📝 Notes** | Markdown notes with live preview, pinning and search. |
| **🎵 Music** | A built-in "record wall" player that also controls Spotify, VLC and any MPRIS player. |
| **🔐 Private vault** | An encrypted vault (AES-256) for sensitive files, with folders, previews and a lock. |
| **🧩 Web apps** | Gmail, YouTube and any site as an app inside NOVA, each with its own private login. |

<table>
  <tr>
    <td><img src="docs/screenshots/assistant.jpg" alt="Assistant answering and opening a web search"><br><sub><b>Ask anything.</b> NOVA answers and opens the search.</sub></td>
    <td><img src="docs/screenshots/workspace.jpg" alt="Calendar in the Workspace"><br><sub><b>Calendar, tasks, files, contacts.</b></sub></td>
  </tr>
  <tr>
    <td><img src="docs/screenshots/notes.jpg" alt="Notes with live preview"><br><sub><b>Notes</b> with live Markdown preview.</sub></td>
    <td><img src="docs/screenshots/vault.jpg" alt="The private vault file browser"><br><sub><b>Private vault</b> for your sensitive files.</sub></td>
  </tr>
  <tr>
    <td><img src="docs/screenshots/music.jpg" alt="Music record wall player"><br><sub><b>Music</b> with the record-wall player.</sub></td>
    <td><img src="docs/screenshots/workflows.jpg" alt="Workflows"><br><sub><b>Workflows</b> you start with one click or one sentence.</sub></td>
  </tr>
</table>

## 🚀 Get started in 3 minutes

You need a Linux computer with Python 3 and Node.js (pnpm or npm). NOVA is developed on KDE Plasma (Kubuntu and openSUSE) and works best there.

```bash
git clone https://github.com/surajsharma1/NOVA.git
cd NOVA
./start.sh
```

The first run creates its own Python environment, installs what it needs and builds the interface. After that, `./start.sh` opens NOVA in seconds. Closing the window hides NOVA to the system tray; a second launch just brings it back.

Next, tell NOVA which AI to use (one minute): open **Assistant → Setup**, pick a provider and paste a free key. Not sure what suits your computer? Run:

```bash
./start.sh --check
```

It looks at your processor and memory (it changes nothing and sends nothing) and tells you which setup to use.

## 💻 Works on any laptop

You do **not** need a powerful computer or a large local model. NOVA has two interchangeable "brains", and either one runs the whole app:

| Setup | What you need | Good for |
|---|---|---|
| **Cloud brain** *(recommended)* | A free key from [Groq](https://console.groq.com/keys), [Gemini](https://aistudio.google.com/apikey), [OpenRouter](https://openrouter.ai/keys), [Cerebras](https://cloud.cerebras.ai) or Mistral, pasted once | Any laptop, even 4 GB of memory and no graphics card. Only the text of a question is sent, never your files. |
| **On-device brain** *(optional)* | 8 GB+ memory, 4+ cores and the small tool-calling model in `models/` (about 270 MB; not included in the repo) | Everyday commands handled on your own computer. |
| **Fully offline** | [Ollama](https://ollama.com) installed; in Setup choose *Custom / local* with `http://localhost:11434/v1` | No cloud at all, using a model your laptop can run. |

If the on-device model isn't there, NOVA notices and uses the cloud brain automatically. Nothing breaks.

## 🔒 Private and safe by design

- **Local first.** Notes, meetings, recordings and settings are stored on your computer in an owner-only folder.
- **It asks before it acts.** Sending an email, deleting a file, restarting or shutting down always waits for your "yes".
- **No accounts, no ads, no telemetry.**
- **Keys stay in your system keyring**, not in files. NOVA never runs as root.
- **Web apps and the vault are walled off.** Each web app has its own private session, and the vault is encrypted before anything is written to disk.

Read the details in the [security model](docs/REFERENCE.md#security-model).

## 🧭 Learn more

| | |
|---|---|
| [Full reference](docs/REFERENCE.md) | The voice assistant, every module, shortcuts and settings in detail |
| [User guide](docs/GUIDE.md) | Using the interface |
| [Third-party notices](docs/THIRD_PARTY.md) | Models, voices and wallpapers NOVA uses, and their licences |

## 🛠 For contributors

```bash
./start.sh --dev            # run with hot reload for the interface
cd web && pnpm run build:web   # build the static web demo (sample data) into web/out-web
QT_QPA_PLATFORM=offscreen .venv/bin/python -m pytest tests/test_assistant.py   # run a test file
```

The desktop app is Python (PySide6, SQLite) with a Next.js interface served from local files. The web demo uses a built-in mock engine (`web/lib/web/`) that is switched on only by `NEXT_PUBLIC_WEB_EDITION=1`, so the desktop build never contains it. Run test files one at a time; running every test in a single process can crash the Qt test harness.

## ⭐ Like it?

If NOVA saves you time, a **star on GitHub** helps a lot, and so does telling a friend who lives in a terminal.

<sub>Built by [Suraj](https://github.com/surajsharma1). Wallpapers in the demo and some models carry their own licences; see the [third-party notices](docs/THIRD_PARTY.md).</sub>
