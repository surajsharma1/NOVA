// Music: a believable "system player" (like Spotify over MPRIS) plus NOVA's own folder player with a ~40 song library. Playback position advances in real time.
import type { Library, LibTrack, MusicPrefs, MusicState, Spectrum } from "@/lib/types";
import { desktopOnly, fail, get, put, type Handlers } from "../../store";

type Loop = "None" | "Track" | "Playlist";
type Track = { id: string; title: string; artist: string; album: string; length: number };
type Player = { idx: number; playing: boolean; started: boolean; pos: number; ref: number; volume: number; shuffle: boolean; loop: Loop };

// [title, artist, album, seconds]
const LIB_ROWS: [string, string, string, number][] = [
  ["Midnight Compile", "Neon Cartridge", "Stack Overflow Summer", 214], ["Segfault Sunrise", "Neon Cartridge", "Stack Overflow Summer", 242], ["Garbage Collector", "Neon Cartridge", "Stack Overflow Summer", 198],
  ["Deploy on Friday", "Neon Cartridge", "Stack Overflow Summer", 263], ["Pull Request Blues", "The Mergeables", "Rebase", 207], ["Fast Forward Only", "The Mergeables", "Rebase", 189],
  ["Detached HEAD", "The Mergeables", "Rebase", 231], ["Cherry Pick", "The Mergeables", "Rebase", 176], ["Warm Cache", "Lo-Fi Lambda", "Idle Cycles", 148], ["Cold Start", "Lo-Fi Lambda", "Idle Cycles", 162],
  ["Thread Safe", "Lo-Fi Lambda", "Idle Cycles", 171], ["Rubber Duck", "Lo-Fi Lambda", "Idle Cycles", 139], ["Coffee Daemon", "Lo-Fi Lambda", "Idle Cycles", 183], ["Monsoon Latency", "Aarav Menon", "Rain Over Bangalore", 287],
  ["Chai Break", "Aarav Menon", "Rain Over Bangalore", 221], ["Metro Line 2", "Aarav Menon", "Rain Over Bangalore", 254], ["Terrace Lights", "Aarav Menon", "Rain Over Bangalore", 233], ["Last Local", "Aarav Menon", "Rain Over Bangalore", 301],
  ["Static Bloom", "Halcyon Drift", "Signal Garden", 268], ["Phase Lock", "Halcyon Drift", "Signal Garden", 245], ["Carrier Wave", "Halcyon Drift", "Signal Garden", 292], ["Quiet Packet", "Halcyon Drift", "Signal Garden", 217],
  ["Overclocked Heart", "Pixel Parade", "Boss Fight", 196], ["Respawn", "Pixel Parade", "Boss Fight", 184], ["Level Select", "Pixel Parade", "Boss Fight", 203], ["Final Boss (Radio Edit)", "Pixel Parade", "Boss Fight", 228],
  ["Paper Planes at 3am", "Mira Solanki", "Small Hours", 256], ["Kitchen Light", "Mira Solanki", "Small Hours", 212], ["Unsent Drafts", "Mira Solanki", "Small Hours", 239], ["Slow Boot", "Mira Solanki", "Small Hours", 274],
  ["Binary Tree Swing", "Kernel Panic Trio", "Jazz Is Not Null", 318], ["Null Pointer Waltz", "Kernel Panic Trio", "Jazz Is Not Null", 285], ["Mutex Mambo", "Kernel Panic Trio", "Jazz Is Not Null", 297], ["Stack Trace Blues", "Kernel Panic Trio", "Jazz Is Not Null", 342],
  ["Open Source Anthem", "Commit Choir", "Good First Issue", 205], ["Merge Conflict Lullaby", "Commit Choir", "Good First Issue", 223], ["LGTM", "Commit Choir", "Good First Issue", 151], ["Semver", "Commit Choir", "Good First Issue", 192],
  ["Tab Spaces War", "Commit Choir", "Good First Issue", 177], ["Hello, World (Remix)", "Aarav Menon", "Singles", 209], ["Sunday Refactor", "Lo-Fi Lambda", "Singles", 167], ["Port 3000", "Neon Cartridge", "Singles", 225],
];
const ROOT = "/home/user/Music";
const LIB: LibTrack[] = LIB_ROWS.map(([title, artist, album, length], i) => ({ id: `t${String(i + 1).padStart(3, "0")}`, title, artist, album, length, folder: `${ROOT}/${album}`, root: ROOT, ext: i % 5 === 4 ? "flac" : "mp3" }));
const SYSTEM: Track[] = [
  ["Afterglow Protocol", "Halcyon Drift", "Signal Garden (Deluxe)", 247], ["Heliotrope", "Mira Solanki", "Small Hours (Live)", 233], ["Glass Elevator", "Neon Cartridge", "Night Shift", 211],
  ["Tidal Memory", "Aarav Menon", "Rain Over Bangalore (Acoustic)", 269], ["Neon Rain", "Pixel Parade", "Arcade Hearts", 198], ["Slow Orbit", "Lo-Fi Lambda", "Deep Work Radio", 175],
].map(([title, artist, album, length], i) => ({ id: `s${i}`, title: title as string, artist: artist as string, album: album as string, length: length as number }));

// ---- one engine for both players
const fresh = (idx: number, playing: boolean): Player => ({ idx, playing, started: playing, pos: playing ? 83 : 0, ref: Date.now(), volume: 0.8, shuffle: false, loop: "Playlist" });
const pick = (n: number, cur: number, shuffle: boolean) => (shuffle && n > 1 ? (cur + 1 + Math.floor(Math.random() * (n - 1))) % n : (cur + 1) % n);

function tick(p: Player, tracks: readonly Track[]): Player {
  if (!p.playing) return { ...p, ref: Date.now() };
  let { idx, pos } = p, playing: boolean = p.playing;
  pos += (Date.now() - p.ref) / 1000;
  for (let guard = 0; guard < 50 && pos >= tracks[idx].length; guard++) {
    pos -= tracks[idx].length;
    if (p.loop !== "Track") idx = pick(tracks.length, idx, p.shuffle);
    if (p.loop === "None" && idx === 0 && !p.shuffle) { playing = false; pos = 0; break; }
  }
  return { ...p, idx, pos, playing, ref: Date.now() };
}

function apply(p: Player, tracks: readonly Track[], name: string, value: unknown): Player {
  const cur = tick(p, tracks), n = tracks.length;
  switch (name) {
    case "Play": {
      if (typeof value === "string") { const i = tracks.findIndex((t) => t.id === value); if (i < 0) throw fail("That song isn't in your library any more."); return { ...cur, idx: i, pos: 0, playing: true, started: true }; }
      return { ...cur, playing: true, started: true };
    }
    case "PlayPause": return { ...cur, playing: !cur.playing, started: true };
    case "Pause": return { ...cur, playing: false };
    case "Stop": return { ...cur, playing: false, pos: 0, started: false };
    case "Next": return { ...cur, idx: pick(n, cur.idx, cur.shuffle), pos: 0, started: true };
    case "Previous": return cur.pos > 3 ? { ...cur, pos: 0 } : { ...cur, idx: (cur.idx - 1 + n) % n, pos: 0, started: true };
    case "SetPosition": return { ...cur, pos: Math.min(Math.max(0, Number(value) || 0), tracks[cur.idx].length - 1) };
    case "Seek": return { ...cur, pos: Math.min(Math.max(0, cur.pos + (Number(value) || 0)), tracks[cur.idx].length - 1) };
    case "Volume": return { ...cur, volume: Math.min(1, Math.max(0, Number(value) || 0)) };
    case "Shuffle": return { ...cur, shuffle: !!value };
    case "Loop": return value === "None" || value === "Track" || value === "Playlist" ? { ...cur, loop: value } : cur;
    default: return cur;
  }
}

const snapshot = (key: string, tracks: readonly Track[], seed: () => Player): { p: Player; state: MusicState } => {
  const p = tick(get<Player>(key, seed), tracks);
  put(key, p);
  const t = tracks[p.idx];
  if (!p.started) return { p, state: { online: true, status: "Stopped", volume: p.volume, shuffle: p.shuffle, loop: p.loop, canSeek: true, canShuffle: true, canLoop: true } };
  const state: MusicState = { online: true, status: p.playing ? "Playing" : "Paused", title: t.title, artist: t.artist, album: t.album, length: t.length, position: p.pos,
    volume: p.volume, shuffle: p.shuffle, loop: p.loop, canSeek: true, canShuffle: true, canLoop: true, id: t.id, artKey: t.id };
  return { p, state };
};

// ---- generated cover art (SVG data URL): two gradient blobs and a ring, coloured from the track id
const hash = (s: string) => [...s].reduce((h, c) => (h * 33 + c.charCodeAt(0)) >>> 0, 5381);
export function artFor(seed: string): string {
  const h = hash(seed), a = h % 360, b = (a + 40 + (h >> 8) % 90) % 360;
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 300 300"><defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="hsl(${a} 70% 48%)"/><stop offset="1" stop-color="hsl(${b} 75% 22%)"/></linearGradient></defs><rect width="300" height="300" fill="url(#g)"/><circle cx="${60 + (h >> 4) % 180}" cy="${70 + (h >> 12) % 150}" r="${70 + h % 40}" fill="hsl(${b} 80% 60%)" opacity=".35"/><circle cx="150" cy="150" r="${52 + (h >> 6) % 20}" fill="none" stroke="#fff" stroke-opacity=".5" stroke-width="3"/><circle cx="150" cy="150" r="9" fill="#fff" fill-opacity=".8"/></svg>`;
  return `data:image/svg+xml;utf8,${encodeURIComponent(svg)}`;
}

// ---- library, players, prefs
const LIB_KEY = "desk.music.roots", SYS = "desk.music.system", LOC = "desk.music.local", PREFS = "desk.music.prefs", OUT = "desk.music.allOutputs", SEL = "desk.music.selected";
const DEFAULT_PREFS: MusicPrefs = { style: "bars", barCount: 48, sensitivity: 1, smoothing: 0.7, colorMode: "art", customColor: "#7C5CFF", mirror: true, glow: true, showArt: true, reactive: true };
const library = (): Library => ({ roots: get<string[]>(LIB_KEY, () => [ROOT]), tracks: LIB, scanning: false, indexed: LIB.length, truncated: false, error: "" });
const BUS = { spotify: "org.mpris.MediaPlayer2.spotify", vlc: "org.mpris.MediaPlayer2.vlc" };
const sysSnap = () => snapshot(SYS, SYSTEM, () => fresh(0, true));
const locSnap = () => snapshot(LOC, LIB, () => fresh(0, false));

function spectrum(): Spectrum {
  const playing = sysSnap().state.status === "Playing" || locSnap().state.status === "Playing";
  if (!playing) return { active: false, levels: new Array(64).fill(0), error: "" };
  const t = Date.now() / 1000;
  const levels = Array.from({ length: 64 }, (_, i) => {
    const bass = Math.max(0, 1 - i / 22) * (0.55 + 0.35 * Math.sin(t * 7.3));
    const body = 0.35 + 0.25 * Math.sin(t * 3.1 + i * 0.4) + 0.2 * Math.sin(t * 5.7 - i * 0.9);
    return Math.min(1, Math.max(0.03, (bass + body * (1 - i / 90)) * (0.8 + Math.random() * 0.35)));
  });
  return { active: true, levels, error: "" };
}

export const musicHandlers: Handlers = {
  "music.state": () => { const { state } = sysSnap(); return { ...state, bus: get(SEL, () => BUS.spotify) }; },
  "music.art": () => ({ dataUrl: artFor(sysSnap().state.title ?? "x") }),
  "music.command": (p: { name: string; value?: unknown }) => { put(SYS, apply(sysSnap().p, SYSTEM, p.name, p.value)); return null; },
  "music.players": () => {
    const sel = get(SEL, () => BUS.spotify), st = sysSnap().state.status ?? "Stopped";
    return [{ bus: BUS.spotify, name: "Spotify", status: st, selected: sel === BUS.spotify }, { bus: BUS.vlc, name: "VLC media player", status: "Stopped", selected: sel === BUS.vlc }];
  },
  "music.selectPlayer": (p: { bus?: string }) => { put(SEL, p.bus ?? BUS.spotify); return p.bus ?? BUS.spotify; },
  "music.installed": () => [{ id: "spotify", name: "Spotify" }, { id: "vlc", name: "VLC media player" }, { id: "elisa", name: "Elisa" }],
  "music.openPlayer": () => { throw desktopOnly("Opening a music player"); },
  "music.spectrum": () => spectrum(),
  "music.prefs.get": () => ({ ...DEFAULT_PREFS, ...get<Partial<MusicPrefs>>(PREFS, () => ({})) }),
  "music.prefs.set": (p: { prefs: Partial<MusicPrefs> }) => put(PREFS, { ...DEFAULT_PREFS, ...p.prefs }),
  "music.allOutputs.get": () => ({ value: get(OUT, () => false) }),
  "music.allOutputs.set": (p: { value: boolean }) => { put(OUT, !!p.value); return null; },
  "music.local.state": () => locSnap().state,
  "music.local.command": (p: { name: string; value?: unknown }) => { put(LOC, apply(locSnap().p, LIB, p.name, p.value)); return null; },
  "music.library.get": () => library(),
  "music.library.art": (p: { id: string }) => ({ dataUrl: LIB.some((t) => t.id === p.id) ? artFor(LIB.find((t) => t.id === p.id)!.album) : null }),
  "music.library.addRoot": (p: { path?: string }) => { if (p.path) put(LIB_KEY, [...new Set([...get<string[]>(LIB_KEY, () => [ROOT]), p.path])]); return library(); },
  "music.library.removeRoot": (p: { path?: string }) => { put(LIB_KEY, get<string[]>(LIB_KEY, () => [ROOT]).filter((r) => r !== p.path)); return library(); },
  "music.library.rescan": () => library(),
  "music.library.discover": () => [{ path: "/home/user/Music/Podcasts", songs: 14 }, { path: "/home/user/Downloads/Albums", songs: 63 }].filter((f) => !get<string[]>(LIB_KEY, () => [ROOT]).includes(f.path)),
};
