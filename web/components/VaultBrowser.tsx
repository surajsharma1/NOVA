"use client";
import { useCallback, useEffect, useMemo, useRef, useState, type KeyboardEvent as ReactKey, type MouseEvent as ReactMouse } from "react";
import { api } from "@/lib/bridge";
import type { VaultExportResult, VaultImportResult, VaultItem, VaultListing, VaultPreview, VaultStatus } from "@/lib/types";
import { FolderPicker } from "./FolderPicker";
import { Icon } from "./VaultIcons";
import { VaultPreviewPane } from "./VaultPreviewPane";
import { fmtDate, fmtSize, joinPath } from "./vaultUtils";
import { PANE } from "./GlassScene";

type SortKey = "name" | "size" | "mtime";
type Note = { tone: "ok" | "err"; text: string };
type Edit = { mode: "mkdir" | "rename"; value: string };

const pill = "inline-flex h-9 cursor-pointer items-center gap-2 rounded-full border border-[#e9e2d0]/20 bg-white/[0.04] px-4 text-[13px] font-semibold tracking-wide text-[#e6dec8] hover:border-[#b8934d]/60 hover:bg-[#b8934d]/15 disabled:cursor-default disabled:opacity-35 disabled:hover:border-[#e9e2d0]/20 disabled:hover:bg-white/[0.04]";
const field = "h-9 rounded-full border border-[#e9e2d0]/20 bg-black/40 px-4 text-[14px] text-[#f1ead8] placeholder:text-[#8f8873] focus:border-[#b8934d]/70";
const PICKER_Z = "z-[70]";
const WEB_DEMO = process.env.NEXT_PUBLIC_WEB_EDITION === "1";

const sorted = (items: VaultItem[], key: SortKey, dir: 1 | -1) =>
  items.toSorted((a, b) => {
    if (a.dir !== b.dir) return a.dir ? -1 : 1;                      // folders always first
    const c = key === "name" ? a.name.localeCompare(b.name, undefined, { numeric: true, sensitivity: "base" }) : a[key] - b[key];
    return (c || a.name.localeCompare(b.name)) * dir;
  });

/** The files inside an unlocked vault (either kind): browse, search, preview, add, export, rename, delete.
 *  Nothing is overwritten: name clashes get "(2)". Delete asks first and is permanent. */
export function VaultBrowser({ vault }: { vault: VaultStatus }) {
  const [list, setList] = useState<VaultListing | null>(null);
  const [sel, setSel] = useState<string[]>([]);
  const [anchor, setAnchor] = useState<string | null>(null);
  const [prev, setPrev] = useState<VaultPreview | null>(null);
  const [hidden, setHidden] = useState(false);
  const [filter, setFilter] = useState("");
  const [sort, setSort] = useState<{ key: SortKey; dir: 1 | -1 }>({ key: "name", dir: 1 });
  const [edit, setEdit] = useState<Edit | null>(null);
  const [note, setNote] = useState<Note | null>(null);
  const [busy, setBusy] = useState("");
  const [adding, setAdding] = useState(false);
  const [exporting, setExporting] = useState(false);
  const [asking, setAsking] = useState(false);
  const [move, setMove] = useState(false);
  const listRef = useRef<HTMLDivElement>(null);
  const seq = useRef(0);
  const id = vault.id;
  const dir = list?.path ?? "";
  const fail = useCallback((e: unknown) => setNote({ tone: "err", text: e instanceof Error ? e.message : String(e) }), []);

  const show = useCallback((l: VaultListing, keep: string[] = []) => {
    setList(l); setSel(keep.filter((n) => l.items.some((i) => i.name === n))); setPrev(null); setEdit(null);
  }, []);
  const go = useCallback((path: string, showHidden = hidden) => {
    api<VaultListing>("vault.files.list", { id, path, hidden: showHidden }).then((l) => { show(l); setFilter(""); setAnchor(null); }).catch(fail);
  }, [id, hidden, show, fail]);
  useEffect(() => { go(""); /* eslint-disable-next-line react-hooks/exhaustive-deps */ }, [id]);

  const rows = useMemo(() => {
    const q = filter.trim().toLowerCase();
    return sorted((list?.items ?? []).filter((i) => !q || i.name.toLowerCase().includes(q)), sort.key, sort.dir);
  }, [list, filter, sort]);
  const chosen = useMemo(() => rows.filter((i) => sel.includes(i.name)), [rows, sel]);
  const one = chosen.length === 1 ? chosen[0] : null;

  // preview of a single selected file (stale answers are dropped)
  useEffect(() => {
    setPrev(null);
    if (!one || one.dir) return;
    const mine = ++seq.current;
    const t = setTimeout(() => {
      api<VaultPreview>("vault.files.preview", { id, path: joinPath(dir, one.name) }).then((p) => { if (mine === seq.current) setPrev(p); })
        .catch((e) => { if (mine === seq.current) setPrev({ name: one.name, size: one.size, kind: "none", reason: e.message }); });
    }, 120);
    return () => clearTimeout(t);
  }, [one, id, dir]);

  const choose = (name: string, e: ReactMouse | { shiftKey?: boolean; ctrlKey?: boolean; metaKey?: boolean }) => {
    if (e.shiftKey && anchor) {
      const a = rows.findIndex((r) => r.name === anchor), b = rows.findIndex((r) => r.name === name);
      if (a >= 0 && b >= 0) { setSel(rows.slice(Math.min(a, b), Math.max(a, b) + 1).map((r) => r.name)); return; }
    }
    setAnchor(name);
    setSel((s) => (e.ctrlKey || e.metaKey ? (s.includes(name) ? s.filter((n) => n !== name) : [...s, name]) : [name]));
  };
  const openItem = (i: VaultItem) => {
    if (i.dir) go(joinPath(dir, i.name));
    else api("vault.files.open", { id, path: joinPath(dir, i.name) }).then(() => setNote({ tone: "ok", text: vault.kind === "nova" ? `Opened a temporary decrypted copy of ${i.name}. Edits are saved back when the vault locks.` : `Opened ${i.name}` })).catch(fail);
  };
  const key = (e: ReactKey) => {
    if (edit || asking) return;
    const idx = one ? rows.findIndex((r) => r.name === one.name) : -1;
    const step = (to: number) => { const r = rows[Math.min(rows.length - 1, Math.max(0, to))]; if (r) { e.preventDefault(); choose(r.name, e); document.getElementById(`vrow-${r.name}`)?.scrollIntoView({ block: "nearest" }); } };
    if (e.key === "ArrowDown") step(idx + 1);
    else if (e.key === "ArrowUp") step(idx < 0 ? 0 : idx - 1);
    else if (e.key === "Enter" && one) openItem(one);
    else if (e.key === "Delete" && chosen.length) setAsking(true);
    else if (e.key === "F2" && one) setEdit({ mode: "rename", value: one.name });
    else if (e.key === "Backspace" && list?.parent != null) { e.preventDefault(); go(list.parent); }
    else if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "a") { e.preventDefault(); setSel(rows.map((r) => r.name)); }
  };

  const submitEdit = () => {
    if (!edit) return;
    const call = edit.mode === "mkdir"
      ? api<VaultListing>("vault.files.mkdir", { id, path: dir, name: edit.value })
      : api<VaultListing>("vault.files.rename", { id, path: joinPath(dir, one!.name), name: edit.value });
    call.then((l) => { show(l, edit.mode === "rename" ? [edit.value.trim()] : []); setNote(null); }).catch(fail);
  };
  const doImport = (sources: string[]) => {
    setAdding(false); setBusy(vault.kind === "nova" ? "Encrypting into the vault…" : "Copying into the vault…"); setNote(null);
    api<VaultImportResult>("vault.files.import", { id, path: dir, sources, removeOriginals: move })
      .then((r) => {
        show(r);
        const base = r.added ? `${vault.kind === "nova" ? "Encrypted" : "Added"} ${r.added} file${r.added === 1 ? "" : "s"}${move ? " and removed the originals" : ""}` : "Nothing was added";
        setNote({ tone: r.skipped ? "err" : "ok", text: r.skipped ? `${base}. ${r.skipped} skipped: ${r.errors[0] ?? ""}` : base });
      }).catch(fail).finally(() => setBusy(""));
  };
  // web demo only: real files from the visitor's device (<= 2 MB each), read in the browser
  const localInput = useRef<HTMLInputElement>(null);
  const addLocal = (list: FileList | File[]) => {
    const picked = Array.from(list);
    if (!picked.length) return;
    setBusy("Encrypting into the vault…"); setNote(null);
    Promise.all(picked.map((f) => (f.size > 2 * 1024 * 1024 ? Promise.resolve({ name: f.name, size: f.size, dataUrl: "" })
      : new Promise<{ name: string; size: number; dataUrl: string }>((ok) => { const r = new FileReader(); r.onload = () => ok({ name: f.name, size: f.size, dataUrl: String(r.result) }); r.onerror = () => ok({ name: f.name, size: f.size, dataUrl: "" }); r.readAsDataURL(f); }))))
      .then((files) => api<VaultImportResult>("vault.files.import", { id, path: dir, sources: [], files: files.filter((f) => f.dataUrl) }).then((r) => {
        const big = files.length - files.filter((f) => f.dataUrl).length;
        show(r);
        setNote({ tone: r.skipped || big ? "err" : "ok", text: `Added ${r.added} file${r.added === 1 ? "" : "s"}${big ? `. ${big} skipped: the web demo keeps files up to 2 MB` : ""}` });
      })).catch(fail).finally(() => setBusy(""));
  };
  const doExport = (folder: string) => {
    setExporting(false); setBusy("Decrypting to your folder…"); setNote(null);
    api<VaultExportResult>("vault.files.export", { id, paths: chosen.map((c) => joinPath(dir, c.name)), folder })
      .then((r) => setNote({ tone: r.errors.length ? "err" : "ok", text: `Exported ${r.exported} file${r.exported === 1 ? "" : "s"} to ${r.folder}${r.errors.length ? `. Problem: ${r.errors[0]}` : ""}` }))
      .catch(fail).finally(() => setBusy(""));
  };
  const doDelete = () => {
    setAsking(false);
    const names = chosen.map((c) => c.name);
    (async () => {
      let last: VaultListing | null = null;
      for (const n of names) last = await api<VaultListing>("vault.files.delete", { id, path: joinPath(dir, n) });
      if (last) show(last);
      setNote({ tone: "ok", text: `Deleted ${names.length} item${names.length === 1 ? "" : "s"}` });
    })().catch(fail);
  };

  const crumbs = dir ? dir.split("/") : [];
  const sortBtn = (k: SortKey, label: string, cls = "") => (
    <button className={`cursor-pointer hover:text-white ${cls}`} onClick={() => setSort((s) => ({ key: k, dir: s.key === k ? (-s.dir as 1 | -1) : 1 }))} aria-label={`Sort by ${label}`}>
      {label}{sort.key === k ? (sort.dir === 1 ? " ↑" : " ↓") : ""}
    </button>
  );
  const empty = list && list.total === 0;

  return (
    <div className="relative flex h-full min-h-0 flex-col gap-3 text-[#ddd5c0]">
      <div className="flex flex-wrap items-center gap-2 text-[14px]">
        <button className="flex cursor-pointer items-center gap-1.5 font-semibold text-[#f1ead8] hover:text-white" onClick={() => go("")}><Icon name="shield" size={15} className="text-[#c9a45c]" />{vault.name}</button>
        {crumbs.map((c, n) => (
          <span key={n} className="flex items-center gap-2"><Icon name="chevron" size={12} className="opacity-50" />
            <button className="cursor-pointer hover:text-white" onClick={() => go(crumbs.slice(0, n + 1).join("/"))}>{c}</button></span>
        ))}
        <span className="ml-auto flex items-center gap-3">
          <label className="relative"><Icon name="search" size={14} className="pointer-events-none absolute left-3.5 top-1/2 -translate-y-1/2 text-[#8f8873]" />
            <input className={`${field} w-[200px] !pl-9`} placeholder="Filter this folder" value={filter} onChange={(e) => setFilter(e.target.value)} aria-label="Filter this folder" /></label>
          <label className="flex cursor-pointer items-center gap-1.5 text-[13px]"><input type="checkbox" checked={hidden} onChange={(e) => { setHidden(e.target.checked); go(dir, e.target.checked); }} />Hidden</label>
        </span>
      </div>

      <div className="flex flex-wrap items-center gap-2">
        <button className={pill} onClick={() => setAdding(true)} disabled={!!busy}><Icon name="plus" />Add files…</button>
        <button className={pill} onClick={() => setEdit({ mode: "mkdir", value: "" })} disabled={!!busy}><Icon name="folder" />New folder</button>
        {WEB_DEMO && (<>
          <button className={pill} onClick={() => localInput.current?.click()} disabled={!!busy}><Icon name="plus" />From this device…</button>
          <input ref={localInput} type="file" multiple hidden onChange={(e) => { if (e.target.files) addLocal(e.target.files); e.target.value = ""; }} />
        </>)}
        <span className="mx-1 h-5 w-px bg-[#e9e2d0]/15" />
        <button className={pill} disabled={!one || !!busy} onClick={() => one && openItem(one)}><Icon name="external" />{one?.dir ? "Open folder" : "Open"}</button>
        <button className={pill} disabled={!chosen.length || !!busy} onClick={() => setExporting(true)}><Icon name="export" />Export…</button>
        <button className={pill} disabled={!one || !!busy} onClick={() => one && setEdit({ mode: "rename", value: one.name })}><Icon name="edit" />Rename</button>
        <button className={`${pill} hover:!border-[#ff6b78]/60 hover:!bg-[#ff6b78]/15`} disabled={!chosen.length || !!busy} onClick={() => setAsking(true)}><Icon name="trash" />Delete</button>
      </div>

      {edit && (
        <form className="flex gap-2" onSubmit={(e) => { e.preventDefault(); submitEdit(); }}>
          <input autoFocus value={edit.value} onChange={(e) => setEdit({ ...edit, value: e.target.value })} maxLength={200} aria-label={edit.mode === "mkdir" ? "Folder name" : "New name"}
            placeholder={edit.mode === "mkdir" ? "Folder name" : "New name"} onKeyDown={(e) => e.key === "Escape" && (e.stopPropagation(), setEdit(null))} className={`${field} flex-1`} />
          <button type="submit" className={pill}>{edit.mode === "mkdir" ? "Create" : "Rename"}</button>
          <button type="button" className={pill} onClick={() => setEdit(null)}>Cancel</button>
        </form>
      )}
      {(busy || note) && (
        <p role="status" className={`rounded-xl border px-4 py-2 text-[13px] ${busy ? "border-[#b8934d]/40 bg-[#b8934d]/10 text-[#ecd9a6]" : note!.tone === "ok" ? "border-[#9be8b4]/30 bg-[#9be8b4]/10 text-[#b9f0cb]" : "border-[#ff8a94]/35 bg-[#ff8a94]/10 text-[#ffb3ba]"}`}>
          {busy || note!.text}
        </p>
      )}

      <div className="grid min-h-0 flex-1 grid-cols-[minmax(0,1.15fr)_minmax(0,1fr)] gap-3 max-lg:grid-cols-1">
        <div {...PANE} className="flex min-h-0 flex-col overflow-hidden rounded-[26px] border border-white/25 bg-white/[0.025] shadow-[0_8px_30px_rgba(0,0,0,.28)] backdrop-blur-[2px]">
          <div className="grid grid-cols-[minmax(0,1fr)_84px_84px] gap-2 border-b border-[#e9e2d0]/10 px-4 py-2 text-[11.5px] font-bold uppercase tracking-[0.14em] text-[#a39c88]">
            {sortBtn("name", "Name", "text-left")}{sortBtn("size", "Size", "text-right")}{sortBtn("mtime", "Modified", "text-right")}
          </div>
          <div ref={listRef} tabIndex={0} onDragOver={(e) => WEB_DEMO && e.preventDefault()} onDrop={(e) => { if (WEB_DEMO && e.dataTransfer.files.length) { e.preventDefault(); addLocal(e.dataTransfer.files); } }} role="listbox" aria-multiselectable aria-label="Files" onKeyDown={key} className="min-h-0 flex-1 overflow-auto p-1.5 focus:outline-none">
            {list?.parent != null && (
              <div className="flex cursor-pointer items-center gap-2 rounded-lg px-3 py-1.5 text-[14px] text-[#a39c88] hover:bg-white/10" onClick={() => go(list.parent!)}><Icon name="up" size={14} />Back</div>
            )}
            {rows.map((i) => {
              const on = sel.includes(i.name);
              return (
                <div key={i.name} id={`vrow-${i.name}`} role="option" aria-selected={on} onClick={(e) => choose(i.name, e)} onDoubleClick={() => openItem(i)}
                  className={`grid cursor-pointer grid-cols-[minmax(0,1fr)_84px_84px] items-center gap-2 rounded-lg px-3 py-1.5 text-[14px] ${on ? "bg-[#b8934d]/22 text-white" : "hover:bg-white/8"}`}>
                  <span className="flex min-w-0 items-center gap-2.5">
                    <Icon name={i.dir ? "folder" : i.kind === "image" ? "image" : i.kind === "text" ? "file" : "archive"} className={i.dir ? "text-[#c9a45c]" : "text-[#9a937f]"} />
                    <span className="truncate">{i.name}</span></span>
                  <span className="text-right text-[12.5px] text-[#a39c88]">{i.dir ? "" : fmtSize(i.size)}</span>
                  <span className="text-right text-[12.5px] text-[#a39c88]">{fmtDate(i.mtime)}</span>
                </div>
              );
            })}
            {empty && !filter && (
              <div className="grid place-items-center px-6 py-14 text-center">
                <Icon name="lock" size={34} className="text-[#b8934d]/70" />
                <p className="mt-3 text-[16px] font-semibold text-[#e6dec8]">{dir ? "This folder is empty" : "Your vault is empty"}</p>
                <p className="mt-1 max-w-[320px] text-[13px] leading-relaxed text-[#a39c88]">{vault.kind === "nova" ? "Add files and they are encrypted straight away; names and contents are hidden on disk." : "Add files to keep them in your CryFS vault."}</p>
                <button className={`${pill} mt-4`} onClick={() => setAdding(true)}><Icon name="plus" />Add files…</button>
              </div>
            )}
            {!empty && rows.length === 0 && <p className="p-6 text-center text-[13px] text-[#a39c88]">Nothing here matches “{filter}”.</p>}
            {list?.truncated && <p className="p-2 text-center text-[12px] text-[#a39c88]">Showing the first entries only. Use the filter to narrow it down.</p>}
          </div>
          <div className="flex items-center justify-between border-t border-[#e9e2d0]/10 px-4 py-1.5 text-[12px] text-[#a39c88]">
            <span>{list ? `${list.total} item${list.total === 1 ? "" : "s"}` : "Loading…"}{sel.length ? ` · ${sel.length} selected` : ""}</span>
            <span>↑↓ move · Enter open · F2 rename · Del delete</span>
          </div>
        </div>
        <div {...PANE} className="min-h-0 overflow-hidden rounded-[26px] p-4 border border-white/25 bg-white/[0.025] shadow-[0_8px_30px_rgba(0,0,0,.28)] backdrop-blur-[2px]">
          <VaultPreviewPane items={chosen} preview={prev} kind={vault.kind} onOpen={openItem} />
        </div>
      </div>

      {asking && (
        <div className="absolute inset-0 z-10 grid place-items-center rounded-2xl bg-black/70" onClick={() => setAsking(false)} onKeyDown={(e) => e.key === "Escape" && (e.stopPropagation(), setAsking(false))}>
          <div className="w-[min(420px,90%)] rounded-2xl border border-[#e9e2d0]/20 bg-[#14110f] p-6" onClick={(e) => e.stopPropagation()} role="alertdialog" aria-label="Confirm delete">
            <p className="text-[17px] font-bold text-[#f1ead8]">Delete {chosen.length === 1 ? `“${chosen[0].name}”` : `${chosen.length} items`}?</p>
            <p className="mt-2 text-[13.5px] leading-relaxed text-[#a39c88]">This permanently removes {chosen.some((c) => c.dir) ? "the folder and everything inside it" : "the file"} from the vault. It can’t be undone.</p>
            <div className="mt-5 flex justify-end gap-2">
              <button className={pill} onClick={() => setAsking(false)} autoFocus>Cancel</button>
              <button className={`${pill} !border-[#ff6b78]/60 !bg-[#ff6b78]/20 !text-[#ffd0d5]`} onClick={doDelete}>Delete permanently</button>
            </div>
          </div>
        </div>
      )}

      <FolderPicker open={adding} files z={PICKER_Z} title="Add to the vault" onClose={() => setAdding(false)} onPick={(folder) => doImport([folder])} onPickFiles={doImport}
        option={{ label: "Move them: remove the originals after they are safely in the vault", checked: move, onChange: setMove }} />
      <FolderPicker open={exporting} z={PICKER_Z} title="Export to which folder?" pickLabel="Export here" onClose={() => setExporting(false)} onPick={doExport} />
    </div>
  );
}
