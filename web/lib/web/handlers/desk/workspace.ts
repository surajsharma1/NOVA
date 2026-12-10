// Workspace (Google, connected): calendar, tasks, contacts, Drive files, Docs and Sheets.
import type { CalEvent, Contact, FileRow, Task } from "@/lib/workspace";
import { desktopOnly, fail, get, put, uid, type Handlers } from "../../store";

const DAY = 864e5;
const pad = (n: number) => String(n).padStart(2, "0");
const ymd = (d: Date) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
const at = (d: Date, hhmm: string) => { const [h, m] = hhmm.split(":").map(Number); return new Date(d.getFullYear(), d.getMonth(), d.getDate(), h, m); };

// ---------------- calendar
type Rule = { title: string; location: string; days: number[]; from: string; to: string };   // days: 0=Sun..6=Sat
const WEEKLY: Rule[] = [
  { title: "NOVA daily standup (solo)", location: "Google Meet", days: [1, 2, 3, 4, 5], from: "09:30", to: "09:45" },
  { title: "1:1 with Arjun (mentoring)", location: "Google Meet", days: [2], from: "17:30", to: "18:15" },
  { title: "Design sync with Maya", location: "Figma call", days: [3], from: "11:00", to: "11:45" },
  { title: "Deep work: voice pipeline", location: "", days: [1, 3], from: "14:00", to: "16:30" },
  { title: "Badminton", location: "Indiranagar Sports Club", days: [4], from: "19:00", to: "20:30" },
  { title: "Weekly review & demo", location: "", days: [5], from: "16:00", to: "17:00" },
  { title: "Open source office hours", location: "Discord", days: [6], from: "11:00", to: "12:00" },
];
type Monthly = { title: string; day: number | "last"; allDay: boolean; from?: string; to?: string; location?: string };
const MONTHLY: Monthly[] = [
  { title: "Rent due", day: 1, allDay: true }, { title: "Team retro (community)", day: 15, allDay: false, from: "18:00", to: "19:00", location: "Discord" },
  { title: "Send invoices", day: "last", allDay: true }, { title: "Cloud bill review", day: 5, allDay: false, from: "10:00", to: "10:30" },
];
/** One-off events, placed by day offset from today so the calendar never looks stale. */
const ONE_OFF: [number, string, string, string, string][] = [
  [-12, "Dentist appointment", "11:30", "12:15", "Smile Care Clinic"], [-6, "Lumen Labs onboarding call", "11:45", "12:30", "Zoom"], [-3, "Coffee with Priya", "16:00", "17:00", "Third Wave Coffee"],
  [0, "Hackathon: final demo prep", "20:00", "21:30", ""], [1, "Design review: assistant overlay", "15:30", "16:15", "Google Meet"], [2, "Dinner with parents", "20:00", "22:00", "Home"],
  [4, "Hackathon submission deadline", "18:00", "18:30", ""], [6, "Flight BLR - DEL", "07:10", "09:55", "Terminal 2"], [9, "Conference: AI Engineers Meetup", "10:00", "17:00", "Bengaluru International Centre"],
  [13, "Sprint planning", "10:00", "11:00", "Google Meet"], [17, "Physio session", "08:30", "09:15", "Core Physio"], [21, "Release 1.0 go/no-go", "15:00", "16:00", "Google Meet"],
  [26, "Friends' trip to Coorg", "00:00", "23:59", "Coorg"],
];

const eventsInRange = (from: Date, to: Date): CalEvent[] => {
  const out: CalEvent[] = [];
  const first = new Date(from.getFullYear(), from.getMonth(), from.getDate() - 1), last = new Date(to.getTime() + DAY);
  for (let d = new Date(first); d <= last; d = new Date(d.getFullYear(), d.getMonth(), d.getDate() + 1)) {
    const key = ymd(d), dow = d.getDay(), dim = new Date(d.getFullYear(), d.getMonth() + 1, 0).getDate();
    WEEKLY.filter((r) => r.days.includes(dow)).forEach((r, i) => out.push({ id: `w-${i}-${r.title.slice(0, 6)}-${key}`, title: r.title, location: r.location, allDay: false, start: at(d, r.from).toISOString(), end: at(d, r.to).toISOString() }));
    MONTHLY.filter((m) => (m.day === "last" ? d.getDate() === dim : d.getDate() === m.day)).forEach((m) =>
      out.push({ id: `m-${m.title.slice(0, 6)}-${key}`, title: m.title, location: m.location ?? "", allDay: m.allDay, start: m.allDay ? key : at(d, m.from!).toISOString(), end: m.allDay ? key : at(d, m.to!).toISOString() }));
  }
  const today = new Date(); today.setHours(0, 0, 0, 0);
  ONE_OFF.forEach(([off, title, a, b, loc]) => {
    const d = new Date(today.getFullYear(), today.getMonth(), today.getDate() + off);
    out.push({ id: `o-${off}-${title.slice(0, 6)}`, title, location: loc, allDay: a === "00:00" && b === "23:59", start: a === "00:00" && b === "23:59" ? ymd(d) : at(d, a).toISOString(), end: a === "00:00" && b === "23:59" ? ymd(d) : at(d, b).toISOString() });
  });
  return out;
};

const MINE = "desk.cal.mine", GONE = "desk.cal.deleted";
function calList(p: { provider?: string; start: string; end: string }): CalEvent[] {
  if (p.provider === "microsoft") return [];
  const from = new Date(p.start), to = new Date(p.end);
  const gone = new Set(get<string[]>(GONE, () => []));
  const overlaps = (e: CalEvent) => new Date(e.allDay ? `${e.start}T00:00:00` : e.start) < to && new Date(e.allDay ? `${e.end}T23:59:59` : e.end) >= from;
  return [...eventsInRange(from, to), ...get<CalEvent[]>(MINE, () => [])].filter((e) => !gone.has(e.id) && overlaps(e))
    .sort((a, b) => (a.allDay ? a.start + "T00" : a.start).localeCompare(b.allDay ? b.start + "T00" : b.start));
}

// ---------------- tasks / contacts
const dueIn = (n: number) => ymd(new Date(Date.now() + n * DAY));
const seedTasks = (): Task[] => [
  { id: "tk1", title: "Record the 90 second hackathon walkthrough", done: false, due: dueIn(2) }, { id: "tk2", title: "Write README section: how NOVA stays local-first", done: false, due: dueIn(3) },
  { id: "tk3", title: "Fix mic permission prompt on Wayland", done: false, due: dueIn(5) }, { id: "tk4", title: "Reply to Lumen Labs security questionnaire", done: false, due: dueIn(1) },
  { id: "tk5", title: "Renew domain nova-assistant.dev", done: false, due: dueIn(12) }, { id: "tk6", title: "Book dentist follow-up", done: false, due: "" },
  { id: "tk7", title: "Review Arjun's FastAPI pull request", done: false, due: dueIn(4) }, { id: "tk8", title: "Pick a name for the plugin API", done: false, due: "" },
];
const CONTACTS: Contact[] = [
  ["Aarav Menon", "aarav.menon@example.com", "+91 555 11201"], ["Arjun Rao", "arjun.rao@example.com", "+91 555 44872"], ["Maya Krishnan", "maya@pixelhaus.design", "+91 555 33410"], ["Priya Nair", "priya.nair@example.com", "+91 555 55119"],
  ["Dev Patel", "dev@lumenlabs.io", "+91 555 20987"], ["Sana Iyer", "sana@lumenlabs.io", ""], ["Rohan Gupta", "rohan.gupta@example.com", "+91 555 77325"], ["Mom", "mom@example.com", "+91 555 10002"],
  ["Dad", "dad@example.com", "+91 555 10001"], ["Ishita Verma", "ishita.verma@example.com", ""], ["Kabir Singh", "kabir@openvoice.org", "+91 555 18833"], ["Neha Joshi", "neha.joshi@example.com", "+91 555 66541"],
  ["GitHub Support", "support@github.com", ""], ["Landlord - Mr. Hegde", "landlord@example.com", "+91 555 77700"], ["Tanmay Bose", "tanmay.bose@example.com", "+91 555 12345"], ["Lena Fischer", "lena.fischer@berlin-ai.de", ""],
].map(([name, email, phone], i) => ({ id: `c${i + 1}`, name, email, phone }));

// ---------------- Drive files
type Item = FileRow & { parent: string };
const ago = (d: number) => new Date(Date.now() - d * DAY).toISOString();
const F = (id: string, name: string, kind: FileRow["kind"], parent: string, days: number, size = 0): Item => ({ id, name, kind, isFolder: kind === "folder", modified: ago(days), size, link: kind === "folder" ? "" : `https://docs.google.com/${id}`, parent });
const ITEMS: Item[] = [
  F("f-nova", "NOVA", "folder", "", 0.3), F("f-rec", "Meeting recordings", "folder", "", 2), F("f-inv", "Invoices", "folder", "", 8), F("f-pers", "Personal", "folder", "", 20),
  F("d-roadmap", "NOVA roadmap 2027", "doc", "f-nova", 0.5), F("d-pitch", "Hackathon pitch script", "doc", "f-nova", 1), F("d-sec", "Security one pager (Lumen Labs)", "doc", "f-nova", 5),
  F("d-notes", "Meeting notes: design review", "doc", "f-nova", 2), F("s-bench", "Voice latency benchmarks", "sheet", "f-nova", 3), F("s-budget", "Hackathon budget", "sheet", "f-nova", 9),
  F("p-deck", "NOVA demo deck", "slides", "f-nova", 1), F("x-arch", "architecture-v3.pdf", "file", "f-nova", 6, 2_400_000), F("x-rec1", "Sprint planning.mp4", "file", "f-rec", 1, 190_000_000),
  F("s-inv", "Invoice tracker 2026", "sheet", "f-inv", 4), F("x-inv", "Invoice-1042.pdf", "file", "f-inv", 10, 88_000), F("d-trip", "Coorg trip plan", "doc", "f-pers", 14), F("s-gym", "Workout log", "sheet", "f-pers", 2),
];
function listFiles(p: { query?: string; folder?: string; kind?: string }) {
  const q = (p.query ?? "").trim().toLowerCase();
  const want = p.kind === "docs" ? ["doc"] : p.kind === "sheets" ? ["sheet"] : null;
  let rows = ITEMS;
  if (want) rows = rows.filter((r) => want.includes(r.kind));
  else if (q) rows = rows.filter((r) => !r.isFolder);
  else rows = rows.filter((r) => r.parent === (p.folder ?? ""));
  if (q) rows = rows.filter((r) => r.name.toLowerCase().includes(q));
  return { files: rows.map(({ parent: _p, ...r }) => r).sort((a, b) => Number(b.isFolder) - Number(a.isFolder) || b.modified.localeCompare(a.modified)), next: "" };   // eslint-disable-line @typescript-eslint/no-unused-vars
}

// ---------------- docs / sheets
const DOC_TEXT: Record<string, string> = {
  "d-roadmap": "NOVA roadmap 2027\n\nQ1: Public web demo, plugin API for workflow steps, provider router with automatic fallback.\nQ2: Windows tray build, shared vaults, better Hindi and Hinglish speech.\nQ3: Team mode for pilots (local-first sync, nothing leaves the laptop by default).\nQ4: Mobile companion for quick notes and approvals.\n\nPrinciples: local first, explain every action the assistant takes, never send an email without a yes.",
  "d-pitch": "Hackathon pitch script (90 seconds)\n\n0:00 - Hook: \"What if your assistant lived on your laptop, not in someone's cloud?\"\n0:15 - Show wake word and a spoken command opening a project.\n0:35 - Meeting mode: live notes, saved automatically to Notes.\n0:55 - Mail and calendar with approval before anything is sent.\n1:15 - Close: open source, local-first, built by one developer.",
  "d-sec": "Security one pager\n\nSecrets live in the OS keyring, never in plain files. Mail uses your own OAuth app. The assistant asks before sending or deleting. Vault contents are encrypted with a key derived from your passphrase and are never uploaded.",
  "d-notes": "Design review: assistant overlay\n\n- Raise contrast of transcript text to AA.\n- Slow the listening pulse to 1.8 s.\n- Collapsible trace for tool calls, closed by default.\n- Esc dismisses, Enter confirms drafts.",
  "d-trip": "Coorg trip plan\n\nDay 1: drive from Bengaluru, check in at the homestay, sunset at Raja's Seat.\nDay 2: Abbey Falls, coffee estate walk, bonfire.\nDay 3: Dubare elephant camp, drive back.",
};
const SHEET_DATA: Record<string, string[][]> = {
  "s-bench": [["Provider", "Model", "p50 (ms)", "p95 (ms)", "WER %", "Notes"], ["A", "fast-1", "310", "620", "8.4", "Fails on Hinglish"], ["B", "balanced-2", "610", "980", "5.1", "Default"], ["Local", "whisper-small", "880", "1500", "6.2", "Offline"], ["Local", "whisper-tiny", "420", "760", "11.8", "Too inaccurate"]],
  "s-budget": [["Item", "Cost (INR)", "Paid"], ["Domain", "1200", "yes"], ["Hosting (demo)", "0", "yes"], ["Mic for video", "3500", "yes"], ["Stickers", "800", "no"], ["Total", "5500", ""]],
  "s-inv": [["Invoice", "Client", "Amount", "Status"], ["1040", "Lumen Labs", "45000", "Paid"], ["1041", "OpenVoice", "18000", "Paid"], ["1042", "Lumen Labs", "45000", "Sent"], ["1043", "Pixelhaus", "22000", "Draft"]],
  "s-gym": [["Date", "Workout", "Duration (min)"], ["Mon", "Push", "55"], ["Wed", "Pull", "50"], ["Thu", "Badminton", "90"], ["Sat", "Legs", "60"]],
};
const colIndex = (s: string) => [...s.toUpperCase()].reduce((n, c) => n * 26 + c.charCodeAt(0) - 64, 0) - 1;
function parseRange(range: string): { r0: number; c0: number; r1: number; c1: number } {
  const m = /^(?:.*!)?([A-Za-z]+)(\d+)(?::([A-Za-z]+)(\d+))?$/.exec((range ?? "").trim());
  if (!m) throw fail("That range isn't valid. Try something like Sheet1!A1:F20.");
  const c0 = colIndex(m[1]), r0 = Number(m[2]) - 1;
  return { r0, c0, r1: m[4] ? Number(m[4]) - 1 : r0, c1: m[3] ? colIndex(m[3]) : c0 };
}
const grid = (id: string) => get<string[][]>(`desk.sheet.${id}`, () => SHEET_DATA[id] ?? [[""]]);
const docText = (id: string) => get<string>(`desk.doc.${id}`, () => DOC_TEXT[id] ?? "(empty document)");

export const workspaceHandlers: Handlers = {
  "cal.list": (p) => calList(p),
  "cal.create": (p: { title: string; location?: string; start: string; end: string }) => {
    if (!String(p.title ?? "").trim()) throw fail("Give the event a title.");
    const e: CalEvent = { id: `u-${uid()}`, title: p.title.trim(), location: p.location ?? "", allDay: false, start: p.start, end: p.end };
    put(MINE, [...get<CalEvent[]>(MINE, () => []), e]);
    return e;
  },
  "cal.delete": (p: { id: string }) => {
    put(MINE, get<CalEvent[]>(MINE, () => []).filter((e) => e.id !== p.id));
    put(GONE, [...get<string[]>(GONE, () => []), p.id]);
    return null;
  },
  "tasks.list": (p: { provider?: string }) => (p.provider === "microsoft" ? [] : get<Task[]>("desk.tasks", seedTasks).filter((t) => !t.done)),
  "tasks.add": (p: { title: string }) => {
    const title = String(p.title ?? "").trim();
    if (!title) throw fail("Write the task first.");
    const t: Task = { id: `tk-${uid()}`, title, done: false, due: "" };
    put("desk.tasks", [...get<Task[]>("desk.tasks", seedTasks), t]);
    return t;
  },
  "tasks.done": (p: { id: string }) => { put("desk.tasks", get<Task[]>("desk.tasks", seedTasks).map((t) => (t.id === p.id ? { ...t, done: true } : t))); return null; },
  "tasks.delete": (p: { id: string }) => { put("desk.tasks", get<Task[]>("desk.tasks", seedTasks).filter((t) => t.id !== p.id)); return null; },
  "contacts.list": (p: { provider?: string; query?: string }) => {
    const q = (p.query ?? "").trim().toLowerCase();
    return p.provider === "microsoft" ? [] : CONTACTS.filter((c) => !q || c.name.toLowerCase().includes(q) || c.email.toLowerCase().includes(q));
  },
  "files.list": (p) => (p.provider === "microsoft" ? { files: [], next: "" } : listFiles(p)),
  "files.download": () => { throw desktopOnly("Downloading files"); },
  "files.open": () => { throw desktopOnly("Opening links in your browser"); },
  "docs.read": (p: { id: string }) => ({ text: docText(p.id) }),
  "docs.append": (p: { id: string; text: string }) => { put(`desk.doc.${p.id}`, `${docText(p.id)}\n${p.text ?? ""}`); return null; },
  "sheets.read": (p: { id: string; range: string }) => {
    const { r0, c0, r1, c1 } = parseRange(p.range), g = grid(p.id);
    return g.slice(r0, r1 + 1).map((row) => row.slice(c0, c1 + 1)).filter((row) => row.some((c) => c !== ""));
  },
  "sheets.write": (p: { id: string; range: string; values: string[][] }) => {
    const { r0, c0 } = parseRange(p.range), next = grid(p.id).map((r) => [...r]);
    (p.values ?? []).forEach((row, i) => row.forEach((v, j) => { while (next.length <= r0 + i) next.push([]); const r = next[r0 + i]; while (r.length <= c0 + j) r.push(""); r[c0 + j] = v; }));
    put(`desk.sheet.${p.id}`, next);
    return null;
  },
};
