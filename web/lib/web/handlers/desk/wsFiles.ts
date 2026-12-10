// Mock of the Drive / Docs / Sheets engine for the web demo; overrides the older mocks in workspace.ts.
import type { DrivePermissions } from "@/lib/workspace";
import { desktopOnly, fail, get, put, uid, type Handlers } from "../../store";
import { docSheetHandlers } from "./wsDocs";
import { SEED_ITEMS, makeItem, type Item } from "./wsFilesData";

const KEY = "desk.drive.items", MAX_UPLOAD = 20 * 1024 * 1024;
const items = () => get<Item[]>(KEY, SEED_ITEMS);
const save = (rows: Item[]) => put(KEY, rows);
const pub = ({ people: _p, access: _a, accessRole: _r, created: _c, description: _d, recent: _rc, ...f }: Item) => f;   // eslint-disable-line @typescript-eslint/no-unused-vars
const find = (id: string) => { const f = items().find((x) => x.id === id); if (!f) throw fail("That file wasn't found."); return f; };
const update = (id: string, patch: (f: Item) => Partial<Item>) => {
  const rows = items(), i = rows.findIndex((x) => x.id === id);
  if (i < 0) throw fail("That file wasn't found.");
  rows[i] = { ...rows[i], ...patch(rows[i]), modified: new Date().toISOString() };
  save(rows);
  return pub(rows[i]);
};
const cleanName = (n: unknown) => { const s = String(n ?? "").replace(/[\x00-\x1f/\\]/g, " ").trim().slice(0, 255); if (!s) throw fail("Give it a name."); return s; };   // eslint-disable-line no-control-regex
const matchType = (f: Item, t: string) => !t || (t === "docs" && f.kind === "doc") || (t === "sheets" && f.kind === "sheet") || (t === "slides" && f.kind === "slides") || (t === "folders" && f.isFolder)
  || (t === "pdf" && f.mime === "application/pdf") || (t === "images" && !!f.mime?.startsWith("image/"));

function list(p: { provider?: string; query?: string; folder?: string; kind?: string; scope?: string; order?: string }) {
  if (p.provider === "microsoft") return { files: [], next: "" };
  const scope = p.scope ?? "mydrive", q = (p.query ?? "").trim().toLowerCase(), kind = p.kind ?? "";
  let rows = items().filter((f) => (scope === "trash") === f.trashed && matchType(f, kind) && (!q || f.name.toLowerCase().includes(q)));
  if (scope === "shared") rows = rows.filter((f) => f.owner !== "Aarav Menon");
  else if (scope === "starred") rows = rows.filter((f) => f.starred);
  else if (scope === "recent") rows = rows.filter((f) => !f.isFolder).sort((a, b) => b.recent.localeCompare(a.recent));
  else if (scope === "mydrive") {
    rows = rows.filter((f) => f.owner === "Aarav Menon");
    if (!q && !kind) rows = rows.filter((f) => f.parent === (p.folder ?? ""));
    else if (p.folder && !q) rows = rows.filter((f) => f.parent === p.folder);
  }
  const by = p.order ?? "modified";
  const cmp = by === "name" ? (a: Item, b: Item) => a.name.localeCompare(b.name) : by === "size" ? (a: Item, b: Item) => b.size - a.size : (a: Item, b: Item) => b.modified.localeCompare(a.modified);
  if (scope !== "recent") rows = [...rows].sort((a, b) => (scope === "mydrive" && !q ? Number(b.isFolder) - Number(a.isFolder) : 0) || cmp(a, b));
  return { files: rows.map(pub), next: "" };
}

const perms = (f: Item): DrivePermissions => ({ people: [{ id: "own", type: "user", role: "owner", email: "aarav.menon@example.com", name: f.owner ?? "" }, ...f.people], general: f.access, generalRole: f.accessRole, link: f.link || `https://drive.google.com/file/d/${f.id}/view` });
const validEmail = (e: string) => /^[^@\s,;<>]{1,64}@[A-Za-z0-9.-]{1,190}\.[A-Za-z]{2,24}$/.test(e);
const uploads = new Map<string, { n: number; bytes: number }>();
const readOnly = (what: string) => { throw desktopOnly(what); };

export const handlers: Handlers = {
  "files.list": (p) => list(p),
  "files.get": (p: { id: string }) => {
    const f = find(p.id), parent = items().find((x) => x.id === f.parent);
    return { ...pub(f), location: parent?.name ?? "My Drive", created: f.created, description: f.description, modifiedBy: f.owner, canEdit: true, exports: f.kind === "doc" ? ["pdf", "docx", "txt"] : f.kind === "sheet" ? ["pdf", "xlsx", "csv"] : f.kind === "slides" ? ["pdf", "pptx"] : [] };
  },
  "files.create": (p: { type: string; name: string; parent?: string }) => {
    if (!["folder", "doc", "sheet"].includes(p.type)) throw fail("Choose folder, document or spreadsheet");
    const f = makeItem(`n-${uid()}`, cleanName(p.name), p.type as Item["kind"], p.parent ?? "", 0);
    save([...items(), f]);
    return pub(f);
  },
  "files.upload": (p: { uploadId: string; index: number; total: number; data: string; name: string; mime?: string; parent?: string }) => {
    if (!/^[A-Za-z0-9_-]{8,64}$/.test(p.uploadId ?? "") || !(p.total > 0 && p.index >= 0 && p.index < p.total)) throw fail("That upload isn't valid.");
    const s = uploads.get(p.uploadId) ?? { n: 0, bytes: 0 };
    s.n += 1; s.bytes += Math.floor(((p.data ?? "").length * 3) / 4);
    uploads.set(p.uploadId, s);
    if (s.bytes > MAX_UPLOAD) { uploads.delete(p.uploadId); throw fail(`That file is over the ${MAX_UPLOAD / 1048576} MB upload limit.`); }
    if (s.n < p.total) return { done: false, received: s.n };
    uploads.delete(p.uploadId);
    const f = makeItem(`n-${uid()}`, cleanName(p.name), "file", p.parent ?? "", 0, s.bytes, { mime: p.mime || "application/octet-stream" });
    save([...items(), f]);
    return { done: true, file: pub(f) };
  },
  "files.rename": (p: { id: string; name: string }) => update(p.id, () => ({ name: cleanName(p.name) })),
  "files.move": (p: { id: string; to?: string }) => {
    if (p.to === p.id) throw fail("A folder can't be moved into itself");
    return update(p.id, () => ({ parent: p.to ?? "" }));
  },
  "files.copy": (p: { id: string; name?: string }) => {
    const f = find(p.id), c = { ...f, id: `n-${uid()}`, name: p.name?.trim() ? cleanName(p.name) : `Copy of ${f.name}`, starred: false, shared: false, people: [], access: "restricted" as const, modified: new Date().toISOString() };
    save([...items(), c]);
    return pub(c);
  },
  "files.star": (p: { id: string; starred?: boolean }) => update(p.id, () => ({ starred: p.starred !== false })),
  "files.trash": (p: { id: string }) => update(p.id, () => ({ trashed: true })),
  "files.restore": (p: { id: string }) => update(p.id, () => ({ trashed: false })),
  "files.deleteForever": (p: { id: string }) => { find(p.id); save(items().filter((f) => f.id !== p.id)); return {}; },
  "files.emptyTrash": () => { save(items().filter((f) => !f.trashed)); return {}; },
  "files.permissions": (p: { id: string }) => perms(find(p.id)),
  "files.share": (p: { id: string; email: string; role?: string }) => {
    const email = String(p.email ?? "").trim(), f = find(p.id);
    if (!validEmail(email)) throw fail("That doesn't look like an email address");
    const person = { id: `pp-${uid()}`, type: "user", role: ["reader", "commenter", "writer"].includes(p.role ?? "") ? p.role! : "reader", email, name: "" };
    update(f.id, (x) => ({ people: [...x.people.filter((q) => q.email !== email), person], shared: true }));
    return person;
  },
  "files.setRole": (p: { id: string; permissionId: string; role: string }) => {
    if (!["reader", "commenter", "writer"].includes(p.role)) throw fail("Choose viewer, commenter or editor");
    update(p.id, (x) => ({ people: x.people.map((q) => (q.id === p.permissionId ? { ...q, role: p.role } : q)) }));
    return {};
  },
  "files.unshare": (p: { id: string; permissionId: string }) => { update(p.id, (x) => ({ people: x.people.filter((q) => q.id !== p.permissionId) })); return {}; },
  "files.setAccess": (p: { id: string; access: string; role?: string }) => {
    if (p.access !== "anyone" && p.access !== "restricted") throw fail("Choose restricted or anyone with the link");
    update(p.id, () => ({ access: p.access as "anyone" | "restricted", accessRole: ["reader", "commenter", "writer"].includes(p.role ?? "") ? p.role! : "reader", shared: p.access === "anyone" }));
    return { general: p.access, generalRole: p.role ?? "reader" };
  },
  "files.download": () => readOnly("Downloading files"),
  "files.export": () => readOnly("Exporting files"),
  "files.open": () => readOnly("Opening links in your browser"),
  ...docSheetHandlers,
};
