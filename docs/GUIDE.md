# Using NOVA — the whole interface

NOVA is one screen: a **dashboard** with a **dock** at the bottom. Nothing else to learn.

## The three zones
| Where | What it is |
| --- | --- |
| **Top bar** | `NOVA` + your name (click NOVA to go Home). **Change background** opens Settings → Appearance. **Log out** (liquid-chrome button) locks NOVA until you sign in again — only shown if the lock is on. |
| **Middle** | The dashboard (Home), or one app open as a glass **window**. |
| **Dock** | Home, Notes, Projects, Docker, Workflows, Meeting, Music, Storage, Assistant, Settings. Click one to open it; the lit icon is the open app. |

## Windows
Every app except Home opens as a window above the dashboard. Close it with the round **✕** at its top-right, or click Home in the dock. A window never overflows: long content scrolls *inside* it and fades out at the bottom edge, and there is always empty room under the last item.

## Home (dashboard)
Clock + greeting, **quick actions** (New note, Start meeting, Ask assistant), and cards: Meeting, Docker, Storage, Assistant, Latest notes, Projects, Workflows, Music. Cards show live data; hover a card and press **Open** to go to its app. `Start` and `Run` buttons on the cards act immediately.

## The apps
- **Notes** — list on the left, editor on the right. Toolbar: headings, bold, italic, lists, to-do, quote, code, link, table, date. **Write / Both / Read** switch the view; **Aa Style** sets font, size, spacing and width. Autosaves after 0.5 s. `Ctrl+N` new, `Ctrl+F` search, `Delete` removes (asks first).
- **Projects** — saved set-ups (folder, editor, terminals, ports). **Browse…** picks the folder. **Start** opens everything. Pin a project to show it on Home.
- **Docker** — containers and images: start/stop/kill/remove, logs, details, prune. Destructive buttons ask first.
- **Workflows** — a to-do list NOVA performs for you. Pick a recipe or **New workflow**, add steps, press **Run now**; the live log shows progress, **Stop** cancels.
- **Meeting** — (Home → Start meeting opens this window.) Type a title (it names the note and files), optionally add agenda/context/notes, **Start meeting**. "Record the screen and sound" is ticked by default; untick it for notes only. A small glass **pill** floats on top (hidden from screen sharing) with Pause, Stop, + Note, Notes, AI. Stopping saves a note and a Markdown file in your recordings folder (default `~/Videos/Meeting`; change it in Settings). The answers to questions asked on the call appear right beside the timer, and you can drag the panel's bottom edge to make it any height. Tick **Remember my screen** once and later recordings skip the screen picker.
- **Music** — now playing with a live visualizer. The card rail at the top is your songs: the middle card is what is playing. The **‹ ›** arrows (or clicking a card) go to the previous / next song in your player and the rail turns to the new card. NOVA learns the order from what it sees playing, so cards to the right say "Next song" until you get there, and cards to the left are songs you already played this session. If you run more than one player (Elisa, Spotify…), small buttons above pick which one NOVA controls. Visualizer style, sensitivity and colours are under **Customize**.
- **Storage** — drive usage and health, safe cleanups for what is installed on your computer (system ones ask for your admin password), and a browser for big folders and files where you can move things to the Trash or delete them.
- **Assistant** — chat with the AI. **Setup** adds API keys (models are picked automatically). **Listen to the call** hears every sound your computer is playing (the meeting, a video, anything) and shows a level meter so you can see it is hearing; questions the other person asks are answered **automatically**, in a short professional answer you can say aloud. Settings → Answers sets the speed, the length (Brief or Detailed) and the text size.
- **Settings** — Appearance (backgrounds), your name, lock, tools, privacy, startup.

## Backgrounds
Settings → Appearance: **Animated nebula** (default), nine **animated backgrounds** (ThreeUI), or **your own pictures** (Add picture or drop files; they are shrunk and kept only on this computer). **Darken** and **Blur** keep text readable.

## Buttons
- **Liquid-metal pills** are the main action of a screen (Save, New note, Start meeting…). Move the pointer over one — the light follows it.
- **Glass buttons** are everything else; they brighten and sweep when hovered, and press down when clicked.
- Red glass = destructive.

## Keyboard
`Ctrl+K` command palette · `Ctrl+1…9` jump to an app · `?` shortcut list · `Enter` signs in on the lock screen.

## Signing in
On start (if the lock is on) you see NOVA crumble into petals; press **Sign in** and enter your **administrator password in the system window**. NOVA never sees the password. **Log out** or the tray's Quit locks it again. Change this in Settings → You.
