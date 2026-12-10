// Required programs, microphone, voice, bluetooth and the demo vault.
import { fail, get, put, type Handlers } from "../../store";
import { vaultDemoHandlers } from "./vaultDemo";
import { readSettings, VOICES, writeSettings } from "./settings";

/* ---- deps ---- */
type DepEntry = { id: string; label: string; purpose: string; exe: string; command: string; note: string; installOnly: boolean; found: string | null; custom: boolean };
const DEP_KEY = "sys.deps", JOB_KEY = "sys.deps.job";
const dep = (id: string, label: string, purpose: string, pkg: string, found: boolean, note = "", installOnly = false): DepEntry => ({
  id, label, purpose, exe: id, command: `sudo zypper --non-interactive install ${pkg}`, note, installOnly, found: found ? `/usr/bin/${id}` : null, custom: false });
const seedDeps = (): DepEntry[] => [
  dep("docker", "Docker", "Containers page and Home summary", "docker", true, "After installing, start it with: sudo systemctl enable --now docker, and add yourself to the docker group (sudo usermod -aG docker $USER), then log out and in again."),
  dep("cryfs", "CryFS", "Private vault", "cryfs", false),
  dep("ffmpeg", "ffmpeg", "Music visualizer, meeting recordings, call listening", "ffmpeg", true, "On openSUSE this may need the Packman repository for full codec support."),
  dep("pactl", "PulseAudio tools (pactl)", "Choosing audio sources for recording", "pulseaudio-utils", true),
  dep("screen-capture", "Screen capture (GStreamer)", "Screen recording in Meeting", "typelib-1_0-Gst-1_0 gstreamer-plugin-pipewire gstreamer-plugins-good gstreamer-plugins-base", true, "Pick a screen once in the Meeting recorder, and NOVA can remember it.", true),
  dep("xdg-open", "xdg-utils", "Opening files and folders in other apps", "xdg-utils", true),
];
const toDep = (d: DepEntry) => ({ id: d.id, label: d.label, purpose: d.purpose, found: d.found, custom: d.custom, canInstall: true, command: d.command, note: d.note, installOnly: d.installOnly });
const deps = () => get<DepEntry[]>(DEP_KEY, seedDeps);
const entry = (id: string) => { const d = deps().find((x) => x.id === id); if (!d) throw fail("NOVA doesn't know that program."); return d; };
const update = (id: string, change: Partial<DepEntry>) => { const next = deps().map((d) => (d.id === id ? { ...d, ...change } : d)); put(DEP_KEY, next); return toDep(next.find((d) => d.id === id)!); };
const INSTALL_MS = 2500;

function installStatus() {
  const job = get<{ id: string; startedAt: number; done: boolean } | null>(JOB_KEY, () => null);
  if (!job) return { id: "", state: "idle", message: "" };
  const label = entry(job.id).label;
  if (Date.now() - job.startedAt < INSTALL_MS) return { id: job.id, state: "running", message: `Installing ${label}… approve the password prompt` };
  if (!job.done) { update(job.id, { found: `/usr/bin/${job.id}` }); put(JOB_KEY, { ...job, done: true }); }
  return { id: job.id, state: "done", message: `${label} is installed.` };
}

/* ---- microphone ---- */
const MICS = [
  { name: "alsa_input.pci-0000_00_1f.3.analog-stereo", label: "Built-in Audio Analog Stereo", builtin: true, bluetooth: false },
  { name: "alsa_input.usb-Blue_Microphones_Yeti_Stereo_Microphone-00.analog-stereo", label: "Yeti Stereo Microphone", builtin: false, bluetooth: false },
  { name: "bluez_input.AC_80_0A_12_34_56.0", label: "Sony WH-1000XM5 (Hands-Free)", builtin: false, bluetooth: true },
  { name: "nova_clean_mic", label: "NOVA Clean Mic (noise + echo removed)", builtin: false, bluetooth: false, clean: true },
];
const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));

async function micTest(p: { source?: string; seconds?: number }) {
  const name = (p.source ?? "").trim();
  if (name && !MICS.some((m) => m.name === name)) throw fail("That microphone isn't connected");
  await sleep(Math.min(Math.max(p.seconds ?? 4, 1), 5) * 300);
  const clean = name === "nova_clean_mic";
  return { ok: true, verdict: "good", advice: clean ? "Sounds clear. NOVA's cleaned microphone is doing its job." : "Sounds clear. NOVA will hear you from a normal speaking distance.",
    peak_db: -6.4, rms_db: -21.8, noise_db: clean ? -61.2 : -52.7, clipped: 0, source: name || MICS[0].name };
}

/* ---- voice ---- */
const SENTENCES = ["Hey Nova, what is the weather like today.", "Hey Nova, open the browser and search for something.", "Hey Nova, set the volume to forty percent.",
  "Hey Nova, play some music and tell me the time.", "Hey Nova, remind me about my meeting tomorrow.", "Hey Nova, take a screenshot and open my downloads folder."];
const VOICE_KEY = "sys.voice.enrolled";
const voiceStatus = () => ({ enrolled: get<boolean>(VOICE_KEY, () => false), model: true, on: readSettings().owner_voice_only, sentences: SENTENCES });

/* ---- bluetooth ---- */
type Bt = { proxy: boolean };
const btStatus = () => ({ player: true, devices: [{ name: "Sony WH-1000XM5", icon: "audio-headphones" }], proxy: { available: true, active: get<Bt>("sys.bt", () => ({ proxy: true })).proxy, enabled: get<Bt>("sys.bt", () => ({ proxy: true })).proxy } });

export const hardwareHandlers: Handlers = {
  "deps.list": () => deps().map(toDep),
  "deps.search": (p) => ({ found: entry(p.id).found ? [entry(p.id).found as string] : [] }),
  "deps.locate": (p) => { if (typeof p.path !== "string" || !p.path.trim()) throw fail("Choose the program or the folder that contains it."); return update(p.id, { found: p.path.trim(), custom: true }); },
  "deps.forget": (p) => update(p.id, { custom: false, found: entry(p.id).id === "cryfs" ? null : `/usr/bin/${entry(p.id).exe}` }),
  "deps.install": (p) => { entry(p.id); put(JOB_KEY, { id: p.id, startedAt: Date.now(), done: false }); return installStatus(); },
  "deps.installStatus": installStatus,
  "mic.list": () => ({ inputs: MICS, selected: readSettings().mic_source }),
  "mic.test": micTest,
  "mic.play": () => ({ ok: true }),
  "voice.list": () => { const cur = readSettings().voice_speaker; return Object.entries(VOICES).map(([id, name]) => ({ id: Number(id), name: name[0].toUpperCase() + name.slice(1), accent: Number(id) >= 20 ? "British" : "American", current: Number(id) === cur })); },
  "voice.preview": (p) => { if (!(Number(p.id) in VOICES)) throw fail("Choose one of the listed voices."); return { ok: true }; },
  "voice.status": voiceStatus,
  "voice.enrol": async () => { await sleep(1500); put(VOICE_KEY, true); return { ok: true, scores: [0.81, 0.78, 0.84, 0.8, 0.77, 0.83], message: "Voice saved.", ...voiceStatus() }; },
  "voice.forget": () => { put(VOICE_KEY, false); writeSettings({ owner_voice_only: false }); return voiceStatus(); },
  "bluetooth.status": btStatus,
  "bluetooth.setProxy": (p) => { put("sys.bt", { proxy: !!p.value }); return btStatus(); },
  ...vaultDemoHandlers,
};
