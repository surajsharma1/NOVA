// Mock of Docs and Sheets for the web demo.
import { fail, get, put, uid, type Handlers } from "../../store";
import { SEED_ITEMS, blocksText, evalCell, makeItem, parseRange, seedDoc, seedTabs, textToBlocks, type Block, type Item, type Tab } from "./wsFilesData";

const ITEMS = "desk.drive.items", MAX_TEXT = 50_000, MAX_ROWS = 200, MAX_COLS = 50;
const docKey = (id: string) => `desk.gdoc.${id}`, sheetKey = (id: string) => `desk.gsheet.${id}`;
const blocks = (id: string) => get<Block[]>(docKey(id), () => seedDoc(id));
const tabs = (id: string) => get<Tab[]>(sheetKey(id), () => seedTabs(id));
const addItem = (kind: "doc" | "sheet", name: string) => {
  const title = String(name ?? "").trim().slice(0, 200);
  if (!title) throw fail("Give it a name.");
  const f = makeItem(`n-${uid()}`, title, kind, "", 0);
  put(ITEMS, [...get<Item[]>(ITEMS, SEED_ITEMS), f]);
  return f;
};
const touch = (id: string) => put(ITEMS, get<Item[]>(ITEMS, SEED_ITEMS).map((f) => (f.id === id ? { ...f, modified: new Date().toISOString(), recent: new Date().toISOString() } : f)));
const text = (v: unknown, what = "text") => { const s = String(v ?? ""); if (!s.trim() || s.length > MAX_TEXT) throw fail(`Write some ${what} (not too long).`); return s; };
const para = (t: string): Block => ({ type: "p", runs: [{ t, b: false, i: false, u: false, link: "" }] });

function window(id: string, range: string) {
  const r = parseRange(range);
  if (!r) throw fail("That range isn't valid (for example Sheet1!A1:C10)");
  const { tab: name, ...box } = r, all = tabs(id), tab = name ? all.find((t) => t.title === name) : all[0];
  if (!tab) throw fail("That tab doesn't exist.");
  return { tab, all, ...box };
}
const colCount = (t: Tab) => Math.max(t.cols ?? 26, ...t.grid.map((r) => r.length));
const rowCount = (t: Tab) => Math.max(t.rows ?? 100, t.grid.length);
const checkTitle = (t: unknown) => { const s = String(t ?? "").split(/\s+/).filter(Boolean).join(" "); if (!s || /[[\]*?:/\\]/.test(s) || s.length > 100) throw fail("A tab name can't be empty or contain [ ] * ? : / \\"); return s; };

export const docSheetHandlers: Handlers = {
  "docs.create": (p: { name: string }) => { const f = addItem("doc", p.name); put(docKey(f.id), textToBlocks(`${f.name}\n`)); return { id: f.id, name: f.name }; },
  "docs.read": (p: { id: string }) => {
    const b = blocks(p.id), t = blocksText(b);
    return { title: get<Item[]>(ITEMS, SEED_ITEMS).find((f) => f.id === p.id)?.name ?? "", text: t, blocks: b, words: (t.match(/\S+/g) ?? []).length, end: t.length + 1 };
  },
  "docs.append": (p: { id: string; text: string }) => { put(docKey(p.id), [...blocks(p.id), para(text(p.text))]); touch(p.id); return {}; },
  "docs.edit": (p: { id: string; action: string; text?: string; level?: number; find?: string; replace?: string; matchCase?: boolean }) => {
    const cur = blocks(p.id);
    if (p.action === "append" || p.action === "paragraph") { put(docKey(p.id), [...cur, para(text(p.text))]); touch(p.id); return {}; }
    if (p.action === "heading") {
      const level = p.level ?? 1;
      if (!Number.isInteger(level) || level < 1 || level > 6) throw fail("Heading level must be 1 to 6");
      put(docKey(p.id), [...cur, { type: `h${level}`, runs: para(text(p.text, "heading text")).runs }]); touch(p.id); return {};
    }
    if (p.action === "replace") {
      const find = String(p.find ?? "");
      if (!find || find.length > 500) throw fail("Enter the text to find");
      let changed = 0;
      const flags = p.matchCase ? "g" : "gi", re = new RegExp(find.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"), flags);
      const next = cur.map((b) => ({ ...b, runs: b.runs.map((r) => ({ ...r, t: r.t.replace(re, () => { changed += 1; return String(p.replace ?? ""); }) })) }));
      put(docKey(p.id), next); touch(p.id);
      return { changed };
    }
    throw fail("That edit isn't supported");
  },
  "sheets.create": (p: { name: string }) => { const f = addItem("sheet", p.name); put(sheetKey(f.id), [{ id: 0, title: "Sheet1", grid: [[""]] }]); return { id: f.id, name: f.name }; },
  "sheets.meta": (p: { id: string }) => ({ title: get<Item[]>(ITEMS, SEED_ITEMS).find((f) => f.id === p.id)?.name ?? "", tabs: tabs(p.id).map((t) => ({ id: t.id, title: t.title, rows: rowCount(t), cols: colCount(t) })) }),
  "sheets.read": (p: { id: string; range: string; formulas?: boolean }) => {
    const { tab, r0, c0, r1, c1 } = window(p.id, p.range);
    const rows = tab.grid.slice(r0, r1 + 1).map((row) => row.slice(c0, c1 + 1).map((c) => (p.formulas ? c : evalCell(c, tab.grid))));
    const out = rows.filter((row, i) => row.some((c) => c !== "") || i < rows.length - 1 && rows.slice(i).some((x) => x.some((c) => c !== "")));
    const width = Math.max(0, ...out.map((r) => r.length));
    return out.map((r) => [...r, ...Array(width - r.length).fill("")]);
  },
  "sheets.write": (p: { id: string; range: string; values: string[][] }) => {
    const { tab, all, r0, c0 } = window(p.id, p.range), v = p.values;
    if (!Array.isArray(v) || !v.length || v.length > MAX_ROWS || v.some((r) => !Array.isArray(r) || !r.length || r.length > MAX_COLS)) throw fail("Send a grid of values (up to 200 rows and 50 columns)");
    if (v.some((r) => r.some((c) => String(c).length > 5000))) throw fail("A cell is too long");
    const grid = tab.grid.map((r) => [...r]);
    v.forEach((row, i) => row.forEach((c, j) => { while (grid.length <= r0 + i) grid.push([]); const r = grid[r0 + i]; while (r.length <= c0 + j) r.push(""); r[c0 + j] = String(c); }));
    put(sheetKey(p.id), all.map((t) => (t.id === tab.id ? { ...t, grid } : t))); touch(p.id);
    return {};
  },
  "sheets.append": (p: { id: string; range: string; values: string[][] }) => {
    const { tab, all } = window(p.id, p.range), v = p.values;
    if (!Array.isArray(v) || !v.length || v.length > MAX_ROWS) throw fail("Send a grid of values (up to 200 rows and 50 columns)");
    put(sheetKey(p.id), all.map((t) => (t.id === tab.id ? { ...t, grid: [...t.grid, ...v.map((r) => r.map(String))] } : t))); touch(p.id);
    return {};
  },
  "sheets.addTab": (p: { id: string; title: string }) => {
    const title = checkTitle(p.title), all = tabs(p.id);
    if (all.some((t) => t.title === title)) throw fail("A tab with that name already exists.");
    const t: Tab = { id: Math.max(...all.map((x) => x.id)) + 1, title, grid: [[""]] };
    put(sheetKey(p.id), [...all, t]);
    return { id: t.id, title };
  },
  "sheets.deleteTab": (p: { id: string; tab: number }) => {
    const all = tabs(p.id);
    if (all.length < 2) throw fail("A spreadsheet needs at least one tab.");
    put(sheetKey(p.id), all.filter((t) => t.id !== p.tab));
    return {};
  },
  "sheets.renameTab": (p: { id: string; tab: number; title: string }) => { const title = checkTitle(p.title); put(sheetKey(p.id), tabs(p.id).map((t) => (t.id === p.tab ? { ...t, title } : t))); return {}; },
  "sheets.addDimension": (p: { id: string; tab: number; dimension: string; count?: number }) => {
    const n = p.count ?? 1;
    if (!["ROWS", "COLUMNS"].includes(p.dimension) || !Number.isInteger(n) || n < 1 || n > 1000) throw fail("Choose rows or columns (1 to 1000)");
    put(sheetKey(p.id), tabs(p.id).map((t) => (t.id !== p.tab ? t : p.dimension === "ROWS" ? { ...t, rows: rowCount(t) + n } : { ...t, cols: colCount(t) + n })));
    return {};
  },
};
