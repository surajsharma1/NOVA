// A temporary, fully working DEMO vault for the web edition. Nothing is encrypted: files live in this browser's storage
// (seeded from vault/seed.ts + static assets in /vault-demo). Any non-empty passphrase unlocks a vault.
import { fail, get, now, put, uid, type Handlers } from "../../store";
import { seedEntries, type VEntry } from "./vault/seed";

type Vault = { id: string; name: string; mounted: boolean; vault: string; mount: string };
type State = { vaults: Vault[]; files: Record<string, VEntry[]> };
type Item = { name: string; dir: boolean; size: number; mtime: number; kind: "folder" | "image" | "text" | "other" };

const KEY = "vault.demo", DEMO_ID = "demo", HINT = "Demo: any passphrase works.";
const MAX_IMPORT = 2 * 1024 * 1024, PREVIEW_CHARS = 20000;
const TEXT_EXT = /\.(txt|md|csv|json|env|m3u|ts|tsx|js|py|log|html|css|ya?ml|toml|ini|sh)$/i;
const IMAGE_EXT = /\.(jpe?g|png|gif|webp|svg|avif)$/i;
const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));

const initial = (): State => ({
  vaults: [{ id: DEMO_ID, name: "Demo vault", mounted: false, vault: "~/.local/share/nova/vaults/demo", mount: "" }],
  files: { [DEMO_ID]: seedEntries(now()) },
});
const load = () => get<State>(KEY, initial);
const save = (s: State) => { put(KEY, s); return s; };
const status = (v: Vault) => ({
  id: v.id, name: v.name, kind: "nova" as const, installed: true, exists: true, mounted: v.mounted, waitSeconds: 0,
  state: v.mounted ? "unlocked" : "locked", error: "", notice: v.mounted ? "" : HINT, vault: v.vault, mount: v.mount,
});
const find = (s: State, id: string) => { const v = s.vaults.find((x) => x.id === id); if (!v) throw fail("That vault is not in the list."); return v; };
const mountedFiles = (s: State, id: string) => { if (!find(s, id).mounted) throw fail("Unlock the vault first."); return s.files[id] ?? (s.files[id] = []); };

/* ---- paths ---- */
const clean = (p: unknown) => (typeof p === "string" ? p.split("/").filter((x) => x && x !== "." && x !== "..").join("/") : "");
const parentOf = (p: string) => p.split("/").slice(0, -1).join("/");
const baseOf = (p: string) => p.split("/").pop() ?? "";
const validName = (n: unknown) => {
  const name = typeof n === "string" ? n.trim() : "";
  if (!name) throw fail("Type a name first.");
  if (/[\\/]/.test(name) || name === "." || name === "..") throw fail("A name can't contain slashes.");
  return name;
};
const exists = (files: VEntry[], path: string) => files.some((f) => f.path.toLowerCase() === path.toLowerCase());
const uniqueName = (files: VEntry[], dir: string, name: string) => {
  const at = (n: string) => (dir ? `${dir}/${n}` : n);
  if (!exists(files, at(name))) return name;
  const dot = name.lastIndexOf("."), stem = dot > 0 ? name.slice(0, dot) : name, ext = dot > 0 ? name.slice(dot) : "";
  for (let i = 2; ; i++) if (!exists(files, at(`${stem} (${i})${ext}`))) return `${stem} (${i})${ext}`;
};
const requireDir = (files: VEntry[], path: string) => { if (path && !files.some((f) => f.dir && f.path === path)) throw fail("That folder doesn't exist any more."); };

const kindOf = (e: VEntry): Item["kind"] => (e.dir ? "folder" : IMAGE_EXT.test(e.path) ? "image" : TEXT_EXT.test(e.path) ? "text" : "other");

function listing(files: VEntry[], path: string, hidden: boolean) {
  requireDir(files, path);
  const items: Item[] = files
    .filter((f) => parentOf(f.path) === path && (hidden || !baseOf(f.path).startsWith(".")))
    .map((f) => ({ name: baseOf(f.path), dir: f.dir, size: f.size, mtime: f.mtime, kind: kindOf(f) }));
  return { path, parent: path ? parentOf(path) : null, items, truncated: false, total: items.length };
}

/* ---- preview ---- */
const dataUrlToBlobUrl = (d: string) => {
  const [head, body = ""] = d.split(",");
  const mime = /data:([^;]+)/.exec(head)?.[1] ?? "application/octet-stream";
  const bin = head.includes("base64") ? atob(body) : decodeURIComponent(body);
  const bytes = Uint8Array.from(bin, (c) => c.charCodeAt(0));
  return URL.createObjectURL(new Blob([bytes], { type: mime }));
};
const entryMime = (e: VEntry) => e.mime ?? (/\.mp4$/i.test(e.path) ? "video/mp4" : /\.(mp3|wav|ogg)$/i.test(e.path) ? "audio/mpeg" : IMAGE_EXT.test(e.path) ? "image/*" : "application/octet-stream");

function preview(e: VEntry) {
  const base = { name: baseOf(e.path), size: e.size, mtime: e.mtime };
  if (e.text !== undefined) {
    const truncated = e.text.length > PREVIEW_CHARS;
    return { ...base, kind: "text" as const, text: truncated ? e.text.slice(0, PREVIEW_CHARS) : e.text, truncated };
  }
  const mime = entryMime(e), src = e.url ?? e.dataUrl ?? "";
  if (mime.startsWith("image/")) return { ...base, kind: "image" as const, dataUrl: src };
  if (mime.startsWith("video/") || mime.startsWith("audio/")) {
    return { ...base, kind: mime.startsWith("video/") ? "video" as const : "audio" as const, url: e.dataUrl ? dataUrlToBlobUrl(e.dataUrl) : src };
  }
  if (mime === "application/pdf" && e.url) return { ...base, kind: "pdf" as const, url: e.url };
  if (e.dataUrl && TEXT_EXT.test(e.path)) return { ...base, kind: "text" as const, text: atobText(e.dataUrl), truncated: false };
  return { ...base, kind: "none" as const, reason: "No preview for this type of file. Use Open to view it, or Export to download it." };
}
const atobText = (d: string) => { try { return new TextDecoder().decode(Uint8Array.from(atob(d.split(",")[1] ?? ""), (c) => c.charCodeAt(0))).slice(0, PREVIEW_CHARS); } catch { return ""; } };

/* ---- open / export (browser side) ---- */
function bytesOf(e: VEntry): { href: string; revoke: boolean } {
  if (e.url) return { href: e.url, revoke: false };
  if (e.dataUrl) return { href: dataUrlToBlobUrl(e.dataUrl), revoke: true };
  return { href: URL.createObjectURL(new Blob([e.text ?? ""], { type: "text/plain;charset=utf-8" })), revoke: true };
}
function download(e: VEntry) {
  const { href, revoke } = bytesOf(e);
  const a = document.createElement("a");
  a.href = href; a.download = baseOf(e.path); document.body.appendChild(a); a.click(); a.remove();
  if (revoke) setTimeout(() => URL.revokeObjectURL(href), 10000);
}
function openInTab(e: VEntry) {
  const { href, revoke } = bytesOf(e);
  if (!window.open(href, "_blank", "noopener")) download(e);     // popup blocked: fall back to a download
  if (revoke) setTimeout(() => URL.revokeObjectURL(href), 60000);
}

/* ---- tree edits ---- */
const withPrefix = (path: string, from: string, to: string) => (path === from ? to : to + path.slice(from.length));
const entryAt = (files: VEntry[], path: string) => { const e = files.find((f) => f.path === path); if (!e) throw fail("That item is no longer in the vault."); return e; };
const slug = (s: string) => s.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "") || "vault";

type ImportFile = { name: string; dataUrl: string; size: number };

function importInto(files: VEntry[], dir: string, sources: unknown, uploaded: unknown) {
  let added = 0, skipped = 0; const errors: string[] = [];
  for (const f of (Array.isArray(uploaded) ? uploaded : []) as ImportFile[]) {
    if (!f?.name || typeof f.dataUrl !== "string") { skipped++; continue; }
    if (f.size > MAX_IMPORT) { skipped++; errors.push(`${f.name} is over 2 MB, which the web demo can't keep.`); continue; }
    const name = uniqueName(files, dir, f.name.replace(/[\\/]/g, "_"));
    files.push({ path: dir ? `${dir}/${name}` : name, dir: false, size: f.size, mtime: now(), dataUrl: f.dataUrl, mime: f.dataUrl.slice(5, f.dataUrl.indexOf(";")) });
    added++;
  }
  for (const src of (Array.isArray(sources) ? sources : []) as string[]) {     // paths chosen in the (mock) file picker: no real bytes exist in a browser
    const name = uniqueName(files, dir, baseOf(String(src)) || "file");
    const text = `Placeholder for ${src}\n\nThe web demo can't read your real disk. Drag files into the vault window, or use "From this device", to add real ones.\n`;
    files.push({ path: dir ? `${dir}/${name}` : name, dir: false, size: text.length, mtime: now(), text, mime: "text/plain" });
    added++;
  }
  return { added, skipped, errors };
}

export const vaultDemoHandlers: Handlers = {
  "vault.list": () => ({ vaults: load().vaults.map(status) }),
  "vault.discover": () => ({ found: [] }),
  "vault.create": async (p) => {
    const name = typeof p.name === "string" ? p.name.trim() : "";
    if (!name) throw fail("Give the vault a name.");
    if (typeof p.password !== "string" || p.password.length < 8) throw fail("Use a password of at least 8 characters.");
    const s = load();
    if (s.vaults.some((v) => v.name.toLowerCase() === name.toLowerCase())) throw fail("You already have a vault with that name.");
    await sleep(600);
    const v: Vault = { id: `${slug(name)}-${uid().slice(0, 4)}`, name, mounted: false, vault: p.folder || `~/.local/share/nova/vaults/${slug(name)}`, mount: "" };
    s.vaults.push(v); s.files[v.id] = [];
    save(s);
    return status(v);
  },
  "vault.unlock": async (p) => {
    if (typeof p.password !== "string" || !p.password.trim()) throw fail("Enter your vault password.");
    const s = load(), v = find(s, p.id);
    await sleep(900);                                   // long enough for the door to "work"
    v.mounted = true; save(s);
    return status(v);
  },
  "vault.lock": async (p) => {
    const s = load(), v = find(s, p.id);
    await sleep(500);
    v.mounted = false; save(s);
    return { ...status(v), notice: `Vault locked. ${HINT}` };
  },
  "vault.open": () => ({ ok: true }),
  "vault.rename": (p) => { const s = load(), v = find(s, p.id); v.name = validName(p.name); save(s); return status(v); },
  "vault.remove": (p) => {
    const s = load(); find(s, p.id);
    s.vaults = s.vaults.filter((v) => v.id !== p.id); delete s.files[p.id];
    save(s);
    return { ok: true };
  },
  "vault.setLocation": (p) => {
    const s = load(), v = find(s, p.id);
    if (typeof p.vault === "string" && p.vault.trim()) v.vault = p.vault.trim();
    if (typeof p.mount === "string") v.mount = p.mount.trim();
    save(s); return status(v);
  },
  "vault.addCryfs": (p) => {
    const s = load(), name = (typeof p.name === "string" && p.name.trim()) || baseOf(String(p.folder ?? "")) || "CryFS vault";
    const v: Vault = { id: `${slug(name)}-${uid().slice(0, 4)}`, name, mounted: false, vault: String(p.folder ?? ""), mount: "" };
    s.vaults.push(v); s.files[v.id] = []; save(s);
    return status(v);
  },
  /** Not used by the UI: restores the sample vault (all edits are discarded). */
  "vault.reset": () => { const s = save(initial()); return { vaults: s.vaults.map(status) }; },

  "vault.files.list": (p) => listing(mountedFiles(load(), p.id), clean(p.path), !!p.hidden),
  "vault.files.preview": (p) => preview(entryAt(mountedFiles(load(), p.id), clean(p.path))),
  "vault.files.open": (p) => { const e = entryAt(mountedFiles(load(), p.id), clean(p.path)); if (e.dir) throw fail("That is a folder."); openInTab(e); return { ok: true }; },
  "vault.files.mkdir": (p) => {
    const s = load(), files = mountedFiles(s, p.id), dir = clean(p.path), name = validName(p.name);
    requireDir(files, dir);
    if (exists(files, dir ? `${dir}/${name}` : name)) throw fail(`“${name}” already exists here.`);
    files.push({ path: dir ? `${dir}/${name}` : name, dir: true, size: 0, mtime: now() });
    save(s); return listing(files, dir, true);
  },
  "vault.files.rename": (p) => {
    const s = load(), files = mountedFiles(s, p.id), from = clean(p.path), name = validName(p.name), dir = parentOf(from);
    const to = dir ? `${dir}/${name}` : name;
    entryAt(files, from);
    if (to !== from && exists(files, to)) throw fail(`“${name}” already exists here.`);
    const moved = files.map((f) => (f.path === from || f.path.startsWith(`${from}/`) ? { ...f, path: withPrefix(f.path, from, to) } : f));
    s.files[p.id] = moved; save(s);
    return listing(moved, dir, true);
  },
  "vault.files.delete": (p) => {
    const s = load(), files = mountedFiles(s, p.id), path = clean(p.path);
    entryAt(files, path);
    s.files[p.id] = files.filter((f) => f.path !== path && !f.path.startsWith(`${path}/`));
    save(s); return listing(s.files[p.id], parentOf(path), true);
  },
  "vault.files.import": async (p) => {
    const s = load(), files = mountedFiles(s, p.id), dir = clean(p.path);
    requireDir(files, dir);
    await sleep(500);
    const r = importInto(files, dir, p.sources, p.files);
    save(s);
    return { ...listing(files, dir, true), ...r };
  },
  "vault.files.export": (p) => {
    const files = mountedFiles(load(), p.id), errors: string[] = []; let exported = 0;
    for (const raw of (Array.isArray(p.paths) ? p.paths : []) as string[]) {
      const e = files.find((f) => f.path === clean(raw));
      if (!e) { errors.push("An item is no longer in the vault."); continue; }
      if (e.dir) { errors.push(`“${baseOf(e.path)}” is a folder; the demo exports files only.`); continue; }
      download(e); exported++;
    }
    return { exported, errors, folder: "your browser's downloads" };
  },
};
