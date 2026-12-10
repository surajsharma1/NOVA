// Seed data and small helpers for the Drive / Docs / Sheets mock (web demo).
import type { DriveFile, DrivePerson } from "@/lib/workspace";

export type Item = DriveFile & { parent: string; people: DrivePerson[]; access: "restricted" | "anyone"; accessRole: string; created: string; description: string; recent: string };
export type Block = { type: string; level?: number; runs: { t: string; b: boolean; i: boolean; u: boolean; link: string }[]; rows?: string[][] };
export type Tab = { id: number; title: string; grid: string[][]; rows?: number; cols?: number };

const DAY = 864e5;
const ago = (d: number) => new Date(Date.now() - d * DAY).toISOString();
const ME = "Aarav Menon";
const mime: Record<string, string> = { folder: "application/vnd.google-apps.folder", doc: "application/vnd.google-apps.document", sheet: "application/vnd.google-apps.spreadsheet", slides: "application/vnd.google-apps.presentation", file: "application/octet-stream" };
const link = (id: string, kind: string) => (kind === "folder" ? "" : `https://docs.google.com/${kind === "sheet" ? "spreadsheets" : "document"}/d/${id}/edit`);

export const makeItem = (id: string, name: string, kind: DriveFile["kind"], parent: string, days: number, size = 0, extra: Partial<Item> = {}): Item => ({
  id, name, kind, isFolder: kind === "folder", modified: ago(days), size, link: link(id, kind), mime: mime[kind], starred: false, shared: false, trashed: false, parent,
  thumbnail: "", owner: ME, people: [], access: "restricted", accessRole: "reader", created: ago(days + 30), description: "", recent: ago(days), ...extra,
});

export const SEED_ITEMS = (): Item[] => [
  makeItem("f-nova", "NOVA", "folder", "", 0.3), makeItem("f-rec", "Meeting recordings", "folder", "", 2), makeItem("f-inv", "Invoices", "folder", "", 8), makeItem("f-pers", "Personal", "folder", "", 20),
  makeItem("d-roadmap", "NOVA roadmap 2027", "doc", "f-nova", 0.5, 0, { starred: true, shared: true, people: [{ id: "p1", type: "user", role: "writer", email: "maya@pixelhaus.design", name: "Maya Krishnan" }] }),
  makeItem("d-pitch", "Hackathon pitch script", "doc", "f-nova", 1), makeItem("d-sec", "Security one pager (Lumen Labs)", "doc", "f-nova", 5, 0, { shared: true, access: "anyone" }),
  makeItem("d-notes", "Meeting notes: design review", "doc", "f-nova", 2), makeItem("s-bench", "Voice latency benchmarks", "sheet", "f-nova", 3, 0, { starred: true }), makeItem("s-budget", "Hackathon budget", "sheet", "f-nova", 9),
  makeItem("p-deck", "NOVA demo deck", "slides", "f-nova", 1), makeItem("x-arch", "architecture-v3.pdf", "file", "f-nova", 6, 2_400_000, { mime: "application/pdf" }),
  makeItem("x-shot", "overlay-mockup.png", "file", "f-nova", 4, 640_000, { mime: "image/png" }), makeItem("x-rec1", "Sprint planning.mp4", "file", "f-rec", 1, 190_000_000, { mime: "video/mp4" }),
  makeItem("s-inv", "Invoice tracker 2026", "sheet", "f-inv", 4), makeItem("x-inv", "Invoice-1042.pdf", "file", "f-inv", 10, 88_000, { mime: "application/pdf" }), makeItem("d-trip", "Coorg trip plan", "doc", "f-pers", 14),
  makeItem("s-gym", "Workout log", "sheet", "f-pers", 2), makeItem("d-shared1", "Lumen Labs: pilot proposal", "doc", "", 3, 0, { owner: "Dev Patel", shared: true, people: [{ id: "p2", type: "user", role: "commenter", email: "aarav.menon@example.com", name: ME }] }),
  makeItem("s-shared1", "OpenVoice contributor list", "sheet", "", 6, 0, { owner: "Kabir Singh", shared: true }), makeItem("d-old", "Old brainstorm", "doc", "f-pers", 40, 0, { trashed: true }),
];

const DOC_TEXT: Record<string, string> = {
  "d-roadmap": "NOVA roadmap 2027\n# Quarters\nQ1: Public web demo, plugin API for workflow steps, provider router with automatic fallback.\nQ2: Windows tray build, shared vaults, better Hindi and Hinglish speech.\nQ3: Team mode for pilots (local-first sync).\nQ4: Mobile companion for quick notes and approvals.\n# Principles\n- Local first\n- Explain every action the assistant takes\n- Never send an email without a yes",
  "d-pitch": "Hackathon pitch script (90 seconds)\n# Beats\n- 0:00 Hook: what if your assistant lived on your laptop?\n- 0:35 Meeting mode: live notes saved to Notes\n- 0:55 Mail and calendar with approval\n- 1:15 Close: open source, local-first",
  "d-sec": "Security one pager\nSecrets live in the OS keyring, never in plain files. The assistant asks before sending or deleting. Vault contents are encrypted and never uploaded.",
  "d-notes": "Design review: assistant overlay\n- Raise contrast of transcript text to AA\n- Slow the listening pulse to 1.8 s\n- Esc dismisses, Enter confirms drafts",
  "d-trip": "Coorg trip plan\n# Day 1\nDrive from Bengaluru, check in, sunset at Raja's Seat.\n# Day 2\nAbbey Falls, coffee estate walk, bonfire.",
};
const run = (t: string, o: Partial<Block["runs"][0]> = {}) => ({ t, b: false, i: false, u: false, link: "", ...o });
/** Plain text to blocks: first line is the title, "# x" a heading, "- x" a bullet, "**x**" prefix is not needed. */
export function textToBlocks(text: string): Block[] {
  return text.split("\n").map((line, i): Block => (i === 0 ? { type: "title", runs: [run(line)] } : line.startsWith("# ") ? { type: "h2", runs: [run(line.slice(2))] }
    : line.startsWith("- ") ? { type: "ul", level: 0, runs: [run(line.slice(2))] } : { type: "p", runs: line ? [run(line)] : [] }));
}
export const seedDoc = (id: string): Block[] => textToBlocks(DOC_TEXT[id] ?? "Untitled\n");
export const blocksText = (b: Block[]) => b.map((x) => (x.type === "table" ? (x.rows ?? []).map((r) => r.join(" | ")).join("\n") : x.runs.map((r) => r.t).join(""))).join("\n");

const SHEETS: Record<string, string[][]> = {
  "s-bench": [["Provider", "Model", "p50 (ms)", "p95 (ms)", "WER %", "Notes"], ["A", "fast-1", "310", "620", "8.4", "Fails on Hinglish"], ["B", "balanced-2", "610", "980", "5.1", "Default"], ["Local", "whisper-small", "880", "1500", "6.2", "Offline"]],
  "s-budget": [["Item", "Cost (INR)", "Paid"], ["Domain", "1200", "yes"], ["Mic for video", "3500", "yes"], ["Stickers", "800", "no"], ["Total", "=SUM(B2:B4)", ""]],
  "s-inv": [["Invoice", "Client", "Amount", "Status"], ["1040", "Lumen Labs", "45000", "Paid"], ["1041", "OpenVoice", "18000", "Paid"], ["1042", "Lumen Labs", "45000", "Sent"]],
  "s-gym": [["Date", "Workout", "Duration (min)"], ["Mon", "Push", "55"], ["Wed", "Pull", "50"], ["Thu", "Badminton", "90"]],
};
export const seedTabs = (id: string): Tab[] => [{ id: 0, title: "Sheet1", grid: SHEETS[id] ?? [[""]] }, ...(id === "s-budget" ? [{ id: 1, title: "Notes", grid: [["Remember", "Keep receipts"]] }] : [])];

const colIndex = (s: string) => [...s.toUpperCase()].reduce((n, c) => n * 26 + c.charCodeAt(0) - 64, 0) - 1;
export function parseRange(range: string): { tab: string; r0: number; c0: number; r1: number; c1: number } | null {
  const m = /^(?:'?((?:[^'!]|'')+?)'?!)?([A-Za-z]{1,3})?(\d+)?(?::([A-Za-z]{1,3})?(\d+)?)?$/.exec((range ?? "").trim());
  if (!m || !/^[A-Za-z0-9_ !:$'.\-]{1,100}$/.test(range) || (!m[2] && !m[1] && !m[3])) return null;
  const c0 = m[2] ? colIndex(m[2]) : 0, r0 = m[3] ? Number(m[3]) - 1 : 0;
  return { tab: (m[1] ?? "").replace(/''/g, "'"), r0, c0, r1: m[5] ? Number(m[5]) - 1 : m[4] || m[2] ? (m[3] ? r0 : 9999) : 9999, c1: m[4] ? colIndex(m[4]) : m[2] ? c0 : 9999 };
}
/** A tiny evaluator so formulas like =SUM(B2:B4) show a value in the demo. */
export function evalCell(raw: string, grid: string[][]): string {
  const m = /^=(SUM|AVERAGE|COUNT|MIN|MAX)\(([A-Z]+)(\d+):([A-Z]+)(\d+)\)$/i.exec(raw.trim());
  if (!m) return raw;
  const [c0, c1, r0, r1] = [colIndex(m[2]), colIndex(m[4]), Number(m[3]) - 1, Number(m[5]) - 1];
  const nums: number[] = [];
  for (let r = r0; r <= r1; r++) for (let c = c0; c <= c1; c++) { const n = Number(grid[r]?.[c]); if ((grid[r]?.[c] ?? "") !== "" && Number.isFinite(n)) nums.push(n); }
  const f = m[1].toUpperCase();
  const v = f === "SUM" ? nums.reduce((a, b) => a + b, 0) : f === "COUNT" ? nums.length : !nums.length ? 0 : f === "AVERAGE" ? nums.reduce((a, b) => a + b, 0) / nums.length : f === "MIN" ? Math.min(...nums) : Math.max(...nums);
  return String(Math.round(v * 100) / 100);
}
