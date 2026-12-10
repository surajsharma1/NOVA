import { desktopOnly } from "../store";
// Web-edition answers for the shell and system pages: profile, settings, backgrounds, storage, docker, deps, voice, bluetooth, vault.
import { UI_API } from "@/lib/version";
import { fail, get, put, uid, type Handlers } from "../store";
import { dockerHandlers } from "./system/docker";
import { hardwareHandlers } from "./system/hardware";
import { readSettings, setSetting } from "./system/settings";
import { storageHandlers } from "./system/storage";

/* ---- profiles: the demo opens straight in as Suraj; the lock is always off ---- */
type ProfileRow = { name: string; lock: boolean };
type Profiles = { active: string; rows: ProfileRow[] };
const PROFILES_KEY = "sys.profiles", NAME_MAX = 60;
const seedProfiles = (): Profiles => ({ active: "Suraj", rows: [{ name: "Suraj", lock: false }, { name: "Guest", lock: false }] });
const profiles = () => get<Profiles>(PROFILES_KEY, seedProfiles);
const REGISTERED_KEY = "sys.registered";
const registered = () => get<boolean>(REGISTERED_KEY, () => false);
const state = () => ({ name: profiles().active, needsSetup: !registered(), lockEnabled: false, locked: false });
const list = () => ({ active: profiles().active, profiles: profiles().rows });

function cleanName(raw: unknown): string {
  if (typeof raw !== "string" || !raw.trim()) throw fail("Please type your name.");
  const name = raw.split(/\s+/).filter(Boolean).join(" ");
  if (name.length > NAME_MAX) throw fail(`Names can be up to ${NAME_MAX} characters.`);
  return name;
}
const taken = (rows: ProfileRow[], name: string, except = "") => rows.some((r) => r.name.toLowerCase() === name.toLowerCase() && r.name !== except);
const addProfile = (p: { name?: unknown }) => {
  const cur = profiles(), name = cleanName(p.name);
  if (taken(cur.rows, name)) throw fail(`There is already a profile called ${name}.`);
  put(PROFILES_KEY, { active: name, rows: [...cur.rows, { name, lock: false }] });
  return state();
};
function updateProfile(p: { name?: unknown }) {
  const cur = profiles();
  if (p.name === undefined || p.name === null) return state();
  const name = cleanName(p.name);
  if (taken(cur.rows, name, cur.active)) throw fail(`There is already a profile called ${name}.`);
  put(PROFILES_KEY, { active: name, rows: cur.rows.map((r) => (r.name === cur.active ? { ...r, name } : r)) });
  return state();
}
function switchProfile(p: { name?: string }) {
  const cur = profiles();
  if (!cur.rows.some((r) => r.name === p.name)) throw fail("That profile doesn't exist.");
  put(PROFILES_KEY, { ...cur, active: p.name });
  return state();
}
function removeProfile(p: { name?: string }) {
  const cur = profiles();
  if (p.name === cur.active) throw fail("Switch to another profile before removing this one.");
  if (!cur.rows.some((r) => r.name === p.name)) throw fail("That profile doesn't exist.");
  put(PROFILES_KEY, { ...cur, rows: cur.rows.filter((r) => r.name !== p.name) });
  return list();
}

/* ---- backgrounds: static pictures in /backgrounds, plus uploads kept as data URLs ---- */
const BUILTIN = ["metallic-ribbons", "holographic-layers", "translucent-ribbons", "phantom", "jatin-gajjar", "milad-fakurian", "montylov", "ryunosuke-kikuno"];
const ANIMATED = ["ribbon-field", "energy-orb", "flow-field"];
const PREF_RANGES: Record<string, [number, number]> = { dim: [0, 90], blur: [0, 24] };
type Upload = { id: string; name: string; data: string; thumb: string };
type BgState = { current: string; prefs: { dim: number; blur: number }; uploads: Upload[]; hidden: string[] };
const BG_KEY = "sys.bg";
const seedBg = (): BgState => ({ current: "metallic-ribbons", prefs: { dim: 45, blur: 0 }, uploads: [], hidden: [] });
const bg = () => get<BgState>(BG_KEY, seedBg);
const saveBg = (change: Partial<BgState>) => put(BG_KEY, { ...bg(), ...change });
const pretty = (id: string) => id.split("-").map((w) => w[0].toUpperCase() + w.slice(1)).join(" ");
const jpeg = (b64: string) => `data:image/jpeg;base64,${b64}`;

function bgItems(s: BgState) {
  const builtin = BUILTIN.filter((id) => !s.hidden.includes(id)).map((id) => ({ id, name: pretty(id), thumb: `/backgrounds/thumbs/${id}.jpg`, current: s.current === id }));
  return [...builtin, ...s.uploads.map((u) => ({ id: u.id, name: u.name, thumb: jpeg(u.thumb), current: s.current === u.id }))];
}
function bgCurrent() {
  const s = bg(), out = { id: "", dataUrl: "", animated: "", ...s.prefs };
  if (s.current.startsWith("anim:")) { const a = s.current.slice(5); return { ...out, animated: ANIMATED.includes(a) ? a : "" }; }
  if (BUILTIN.includes(s.current) && !s.hidden.includes(s.current)) return { ...out, id: s.current, dataUrl: `/backgrounds/${s.current}.jpg` };
  const up = s.uploads.find((u) => u.id === s.current);
  return up ? { ...out, id: up.id, dataUrl: jpeg(up.data) } : out;
}
const known = (s: BgState, id: string) => (BUILTIN.includes(id) && !s.hidden.includes(id)) || s.uploads.some((u) => u.id === id);

function bgSelect(p: { id?: string | null }) {
  const s = bg(), id = p.id ?? "";
  if (id.startsWith("anim:")) { if (!ANIMATED.includes(id.slice(5))) throw fail("That animated background doesn't exist."); }
  else if (id && !known(s, id)) throw fail("That background no longer exists.");
  saveBg({ current: id });
  return null;
}
function bgAdd(p: { name?: string; data?: string; thumb?: string }) {
  if (typeof p.data !== "string" || !p.data || typeof p.thumb !== "string") throw fail("That picture couldn't be read.");
  const s = bg();
  if (s.uploads.length >= 24) throw fail("You can keep up to 24 backgrounds. Delete one first.");
  const id = `up-${uid()}`;
  saveBg({ uploads: [...s.uploads, { id, name: (p.name || "Picture").slice(0, 60), data: p.data, thumb: p.thumb }] });
  return { id };
}
function bgDelete(p: { id?: string }) {
  const s = bg();
  if (!p.id || !known(s, p.id)) throw fail("That background no longer exists.");
  saveBg({ uploads: s.uploads.filter((u) => u.id !== p.id), hidden: BUILTIN.includes(p.id) ? [...s.hidden, p.id] : s.hidden, current: s.current === p.id ? "" : s.current });
  return null;
}
function bgPrefs(p: Record<string, unknown> | undefined) {
  const cur = bg().prefs, next: Record<string, number> = { ...cur };
  for (const [k, v] of Object.entries(p ?? {})) {
    const range = PREF_RANGES[k];
    if (!range || typeof v !== "number" || v < range[0] || v > range[1]) throw fail(`That value isn't allowed for “${k}”.`);
    next[k] = v;
  }
  if (p && Object.keys(p).length) saveBg({ prefs: next as BgState["prefs"] });
  return next;
}

export const handlers: Handlers = {
  "app.ping": () => ({ pong: true, api: UI_API }),
  "app.restart": () => ({ ok: true }),
  "profile.get": state,
  "profiles.list": list,
  "profile.setup": (p: { name?: unknown }) => {            // the web demo's registration screen: the visitor's name becomes the profile
    const name = cleanName(p.name);
    put(PROFILES_KEY, { active: name, rows: [{ name, lock: false }, { name: "Guest", lock: false }] });
    put(REGISTERED_KEY, true);
    return state();
  },
  "profile.add": addProfile,
  "profile.update": updateProfile,
  "profile.switch": switchProfile,
  "profile.remove": removeProfile,
  "auth.lock": state,                  // the lock is disabled in the demo: "log out" just re-opens
  "auth.unlock": state,
  "settings.getAll": readSettings,
  "settings.set": setSetting,
  "theme.system": () => ({}),
  "bg.list": () => bgItems(bg()),
  "bg.current": bgCurrent,
  "bg.select": bgSelect,
  "bg.prefs": bgPrefs,
  "bg.add": bgAdd,
  "bg.delete": bgDelete,
  "export.meeting": () => ({ path: "~/NOVA/Meetings/meeting.md" }),
  "export.openFolder": () => { throw desktopOnly("Opening a folder"); },
  ...storageHandlers,
  ...dockerHandlers,
  ...hardwareHandlers,
};
