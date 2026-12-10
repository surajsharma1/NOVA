// Notes: seeded notes + the notes.* / export.notes handlers. The helpers are shared with workflows and the assistant.
import type { Note, NoteItem } from "@/lib/types";
import { fail, get, put, type Handlers } from "../../store";

type Stored = { id: number; title: string; body: string; pinned: boolean; createdAt: string; updatedAt: string };
type NoteStyle = { font: string; custom: string; size: number; lineHeight: number; width: string; align: string; view: string; paragraphGap: number };

const KEY = "notes";
const MIN = 60_000, HOUR = 3_600_000, DAY = 86_400_000;
const ago = (ms: number) => new Date(Date.now() - ms).toISOString();

const SEED: { title: string; body: string; pinned: boolean; age: number }[] = [
  { title: "NOVA — launch checklist", pinned: true, age: 25 * MIN, body: "# NOVA launch checklist\n\n- [x] Wake word \"Hey Nova\" tuned for noisy rooms\n- [x] Live meeting transcript < 2s latency\n- [x] Encrypted vault (unlock with passphrase)\n- [ ] Record the 90-second demo video\n- [ ] Write the Devpost story\n- [ ] Final pass on the web demo (no backend, all mock data)\n\n**Deadline:** Friday 6pm. Ship it, then sleep." },
  { title: "Standup — product sync", pinned: true, age: 3 * HOUR, body: "## Standup\n\n**Yesterday**\n- Finished the Docker page (logs, stats, prune)\n- Fixed mic selection on PipeWire\n\n**Today**\n- Workflows: run history + stop button\n- Polish the assistant step trace\n\n**Blockers**\n- Gmail OAuth consent screen still in review" },
  { title: "Ideas backlog", pinned: true, age: 1 * DAY + 2 * HOUR, body: "# Ideas\n\n1. Ask Nova *\"what did we decide about pricing?\"* and have it search meeting transcripts\n2. Per-project context: Nova knows which repo you're in\n3. Workflow triggers: \"when I plug in my dock, start my coding session\"\n4. Menu-bar quick capture with a global shortcut\n5. Local Whisper model so call listening works offline\n\n> Keep it local-first. Anything that phones home needs an explicit opt-in." },
  { title: "Meeting — Acme design review", pinned: false, age: 2 * DAY, body: "# Acme design review\n\n**Attendees:** Priya, Marcus, Elena, Suraj\n\n## Decisions\n- Go with the card layout for the dashboard\n- Dark theme is the default, light theme follows in v1.1\n\n## Action items\n- [ ] Suraj: send updated Figma export by Wednesday\n- [ ] Priya: review accessibility contrast ratios\n- [ ] Marcus: confirm API rate limits with the vendor" },
  { title: "Interview prep — systems design", pinned: false, age: 3 * DAY + 5 * HOUR, body: "# Systems design prep\n\n- **Rate limiter:** token bucket vs sliding window, Redis Lua script\n- **URL shortener:** base62 ids, read-heavy so cache first\n- **Chat system:** websockets, fan-out on write for small rooms\n\nStory to tell: how NOVA streams STT segments to the answer pipeline without blocking the audio thread." },
  { title: "Groceries & errands", pinned: false, age: 4 * DAY, body: "- Oat milk\n- Coffee beans (the dark roast)\n- Eggs\n- Printer paper\n- Pick up parcel from the post office\n- Renew gym membership" },
  { title: "Bug: wake word fires on podcasts", pinned: false, age: 5 * DAY + 3 * HOUR, body: "## Repro\nPlay a podcast where the host says \"hey, no vah\" fast. Wake detector triggers at ~0.62 confidence.\n\n## Ideas\n- Raise threshold to 0.7 when system audio is playing\n- Require the owner's voice (speaker embedding) — already behind `owner_voice_only`\n- Add a short cooldown after a false trigger\n\n```py\nif system_audio_active and score < 0.7:\n    return None\n```" },
  { title: "Reading list", pinned: false, age: 6 * DAY, body: "- *Designing Data-Intensive Applications* — chapters 5-7\n- *The Pragmatic Programmer* (re-read)\n- Paper: \"Whisper: Robust Speech Recognition via Large-Scale Weak Supervision\"\n- Blog: how Linux PipeWire routes audio\n- Talk: local-first software (Ink & Switch)" },
  { title: "Weekly review — Dec 2026", pinned: false, age: 7 * DAY, body: "# Weekly review\n\n**Wins**\n- Meeting recorder + transcript merged\n- First external tester gave feedback (\"feels like magic\")\n\n**Misses**\n- Skipped the gym 3 days\n- Didn't answer Elena's email until Thursday\n\n**Next week**\n- Demo polish, then outreach to 5 beta users" },
  { title: "Docker compose cheatsheet", pinned: false, age: 9 * DAY, body: "```bash\ndocker compose up -d --build\ndocker compose logs -f web\ndocker compose exec db psql -U nova\ndocker system prune --volumes   # careful!\n```\n\nPorts: web 3000, api 8000, postgres 5432, redis 6379." },
  { title: "Trip — Goa in January", pinned: false, age: 11 * DAY, body: "## Plan\n- 14-18 Jan, flights booked (6E 5123)\n- Stay near Palolem, 3 nights\n- Rent a scooter, no laptop (maybe one commit a day)\n\n## Pack\nCharger, sunscreen, offline maps, Kindle" },
  { title: "Pricing thoughts", pinned: false, age: 13 * DAY, body: "NOVA stays **free and open source**. Possible paid extras later:\n\n| Tier | What | Price |\n|---|---|---|\n| Free | Everything local | $0 |\n| Sync | Encrypted multi-device sync | $4/mo |\n| Team | Shared workflows | $8/seat |\n\nNo ads, no data selling. Ever." },
];

function seed(): Stored[] {
  return SEED.map((s, i) => ({ id: i + 1, title: s.title, body: s.body, pinned: s.pinned, createdAt: ago(s.age + DAY), updatedAt: ago(s.age) }));
}
const all = () => get<Stored[]>(KEY, seed);
const item = (n: Stored): NoteItem => ({ id: n.id, title: n.title, pinned: n.pinned, preview: n.body.split(/\s+/).join(" ").slice(0, 120), updatedAt: n.updatedAt });
const sorted = (list: Stored[]) => [...list].sort((a, b) => Number(b.pinned) - Number(a.pinned) || b.updatedAt.localeCompare(a.updatedAt) || b.id - a.id);
const byId = (id: unknown) => all().find((n) => n.id === Number(id));

export function listNotes(query = "", limit = 0): NoteItem[] {
  const q = query.trim().toLowerCase();
  const hits = sorted(all()).filter((n) => !q || n.title.toLowerCase().includes(q) || n.body.toLowerCase().includes(q));
  return (limit > 0 ? hits.slice(0, limit) : hits).map(item);
}
export function createNote(title = "", body = ""): number {
  const list = all();
  const id = list.reduce((m, n) => Math.max(m, n.id), 0) + 1;
  const stamp = new Date().toISOString();
  put(KEY, [...list, { id, title: title.slice(0, 200), body, pinned: false, createdAt: stamp, updatedAt: stamp }]);
  return id;
}
/** Finds a note by (part of) its title, newest first. */
export function findNote(name: string): Stored | undefined {
  const q = name.trim().toLowerCase();
  if (!q) return undefined;
  const list = sorted(all());
  return list.find((n) => n.title.toLowerCase() === q) ?? list.find((n) => n.title.toLowerCase().includes(q));
}
export function appendToNote(id: number, text: string): void {
  put(KEY, all().map((n) => (n.id === id ? { ...n, body: `${n.body.replace(/\s+$/, "")}\n${text}\n`, updatedAt: new Date().toISOString() } : n)));
}

const STYLE_DEFAULT: NoteStyle = { font: "sans", custom: "", size: 15, lineHeight: 1.7, width: "normal", align: "left", view: "split", paragraphGap: 10 };
const CHOICES: Record<string, string[]> = { font: ["sans", "serif", "mono", "rounded", "handwriting"], width: ["narrow", "normal", "wide", "full"], align: ["left", "justify"], view: ["edit", "split", "preview"] };
const RANGES: Record<string, [number, number]> = { size: [11, 32], lineHeight: [1.2, 2.4], paragraphGap: [0, 32] };

function cleanStyle(raw: Record<string, unknown>): NoteStyle {
  const out: Record<string, unknown> = { ...STYLE_DEFAULT };
  for (const [k, v] of Object.entries(raw)) {
    if (!(k in STYLE_DEFAULT)) continue;
    const ok = k === "custom" ? typeof v === "string" && /^[A-Za-z0-9 _-]{0,40}$/.test(v)
      : CHOICES[k] ? CHOICES[k].includes(String(v))
      : typeof v === "number" && v >= RANGES[k][0] && v <= RANGES[k][1];
    if (!ok) throw fail(`That value isn't allowed for “${k}”.`);
    out[k] = v;
  }
  return out as NoteStyle;
}

export const notesHandlers: Handlers = {
  "notes.list": (p) => listNotes(String(p?.query ?? ""), Number(p?.limit ?? 0)),
  "notes.get": (p): Note => {
    const n = byId(p?.id);
    if (!n) throw fail("Note not found");
    return { ...item(n), body: n.body };
  },
  "notes.create": (p) => ({ id: createNote(String(p?.title ?? ""), String(p?.body ?? "")) }),
  "notes.update": (p) => {
    const updatedAt = new Date().toISOString();
    put(KEY, all().map((n) => (n.id === Number(p?.id) ? { ...n, title: String(p?.title ?? "").slice(0, 200), body: String(p?.body ?? ""), updatedAt } : n)));
    return { updatedAt };
  },
  "notes.setPinned": (p) => { put(KEY, all().map((n) => (n.id === Number(p?.id) ? { ...n, pinned: Boolean(p?.pinned) } : n))); return null; },
  "notes.delete": (p) => { put(KEY, all().filter((n) => n.id !== Number(p?.id))); return null; },
  "notes.style": () => cleanStyle(get<Record<string, unknown>>("notes.style", () => ({ ...STYLE_DEFAULT }))),
  "notes.setStyle": (p) => put("notes.style", cleanStyle({ ...get<Record<string, unknown>>("notes.style", () => ({ ...STYLE_DEFAULT })), ...(p ?? {}) })),
  "export.notes": () => ({ path: `~/Documents/NOVA/exports/notes-${new Date().toISOString().slice(0, 10)}.md` }),
};
