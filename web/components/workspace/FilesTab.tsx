"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import { Button } from "@/components/Button";
import { Confirm } from "@/components/Confirm";
import { Empty, chip, inputCls } from "@/components/ui";
import { api } from "@/lib/bridge";
import { useNotify, useToast } from "@/lib/toast";
import type { AcctId, DriveFile, DriveScope } from "@/lib/workspace";
import { DetailsPanel } from "./files/DetailsPanel";
import { FileList } from "./files/FileList";
import { MoveDialog } from "./files/MoveDialog";
import { NameDialog } from "./files/NameDialog";
import { ShareDialog } from "./files/ShareDialog";
import { MAX_UPLOAD, SCOPES, SORTS, TYPES, chunks } from "./files/util";

type Page = { files: DriveFile[]; next: string };
type Dialog = null | { kind: "folder" | "doc" | "sheet" } | { kind: "rename" | "move" | "share" | "copy" | "trash" | "forever"; file: DriveFile } | { kind: "empty" };
const NEW_LABEL = { folder: "New folder", doc: "New document", sheet: "New spreadsheet" } as const;

export function FilesTab({ provider }: { provider: AcctId }) {
  const toast = useToast(), notify = useNotify();
  const google = provider === "google";
  const [scope, setScope] = useState<DriveScope>("mydrive"), [trail, setTrail] = useState<{ id: string; name: string }[]>([]);
  const [q, setQ] = useState(""), [query, setQuery] = useState(""), [type, setType] = useState(""), [order, setOrder] = useState("modified"), [view, setView] = useState<"list" | "grid">("list");
  const [rows, setRows] = useState<DriveFile[] | null>(null), [next, setNext] = useState(""), [sel, setSel] = useState<DriveFile | null>(null);
  const [dialog, setDialog] = useState<Dialog>(null), [details, setDetails] = useState(false), [busy, setBusy] = useState(""), [newMenu, setNewMenu] = useState(false);
  const input = useRef<HTMLInputElement>(null);
  const folder = trail.at(-1)?.id ?? "";

  const params = useCallback((page = "") => ({ provider, query, folder: scope === "mydrive" ? folder : "", kind: type, scope, order, page }), [provider, query, folder, type, scope, order]);
  const load = useCallback(() => {
    setRows(null);
    return api<Page>("files.list", params()).then((r) => { setRows(r.files); setNext(r.next); }).catch((e) => { setRows([]); toast(e); });
  }, [params, toast]);
  useEffect(() => { void load(); }, [load]);
  useEffect(() => { setScope("mydrive"); setTrail([]); setQ(""); setQuery(""); setType(""); setSel(null); }, [provider]);

  const more = () => api<Page>("files.list", params(next)).then((r) => { setRows((l) => [...(l ?? []), ...r.files]); setNext(r.next); }).catch(toast);
  const pickScope = (s: DriveScope) => { setScope(s); setTrail([]); setSel(null); setDetails(false); setQuery(""); setQ(""); };
  const gotoCrumb = (i: number) => { setTrail(trail.slice(0, i)); setSel(null); };
  const open = (f: DriveFile) => {
    if (f.isFolder) { setTrail([...trail, { id: f.id, name: f.name }]); setSel(null); } else if (f.link) void api("files.open", { url: f.link }).catch(toast);
  };
  const call = async (method: string, extra: object, done = "") => {
    setBusy(method);
    try { const r = await api(method, { provider, ...extra }); if (done) notify(done); await load(); return r; } catch (e) { toast(e); } finally { setBusy(""); }
  };
  const download = async (f: DriveFile, format = "") => {
    setBusy("download");
    try {
      const { path } = format ? await api<{ path: string }>("files.export", { provider, id: f.id, format }) : await api<{ path: string }>("files.download", { provider, id: f.id });
      notify(`Saved to ${path}`);
    } catch (e) { toast(e); } finally { setBusy(""); }
  };

  const upload = async (list: FileList | null) => {
    const files = Array.from(list ?? []);
    if (input.current) input.current.value = "";
    for (const f of files) {
      if (f.size > MAX_UPLOAD) { toast(new Error(`"${f.name}" is over the ${MAX_UPLOAD / 1048576} MB upload limit. Add bigger files in Drive on the web.`)); continue; }
      const uploadId = `u${Date.now().toString(36)}${Math.random().toString(36).slice(2, 10)}`;
      setBusy("upload");
      try {
        for await (const c of chunks(f)) await api("files.upload", { provider, uploadId, name: f.name, mime: f.type, parent: folder, ...c });
        notify(`Uploaded ${f.name}`);
      } catch (e) { toast(e); break; } finally { setBusy(""); }
    }
    await load();
  };

  const submitName = async (name: string) => {
    const d = dialog; setDialog(null);
    if (!d) return;
    if (d.kind === "folder" || d.kind === "doc" || d.kind === "sheet") await call("files.create", { type: d.kind, name, parent: folder }, "Created");
    else if (d.kind === "rename") await call("files.rename", { id: d.file.id, name }, "Renamed");
    else if (d.kind === "copy") await call("files.copy", { id: d.file.id, name }, "Copy created");
  };
  const confirmDelete = async () => {
    const d = dialog; setDialog(null);
    if (d?.kind === "trash") { await call("files.trash", { id: d.file.id }, "Moved to trash"); setSel(null); }
    else if (d?.kind === "forever") { await call("files.deleteForever", { id: d.file.id }, "Deleted forever"); setSel(null); }
    else if (d?.kind === "empty") await call("files.emptyTrash", {}, "Trash emptied");
  };

  const trashed = scope === "trash", ok = (s: string) => busy === s;
  const dialogFile = dialog && "file" in dialog ? dialog.file : null;
  const show = rows;
  return (
    <div className="grid gap-3 md:grid-cols-[190px_1fr]">
      {google ? (
        <nav aria-label="Drive sections" className="flex gap-1.5 overflow-x-auto md:grid md:content-start md:gap-1 md:overflow-visible">
          {SCOPES.map((s) => (
            <button key={s.id} aria-pressed={scope === s.id} onClick={() => pickScope(s.id)}
              className={`flex shrink-0 items-center gap-2 rounded-btn px-3 py-2 text-left text-[13px] transition-colors ${scope === s.id ? "bg-accent/30 text-ink" : "text-muted hover:bg-white/[0.1] hover:text-ink"}`}>
              <span aria-hidden>{s.icon}</span>{s.label}
            </button>
          ))}
        </nav>
      ) : <div className="hidden md:block" />}
      <div className="grid min-w-0 content-start gap-3">
        <div className="flex flex-wrap items-center gap-2">
          <form className="min-w-[160px] flex-1" onSubmit={(e) => { e.preventDefault(); setQuery(q.trim()); setTrail([]); }}>
            <input className={inputCls} value={q} onChange={(e) => { setQ(e.target.value); if (!e.target.value) setQuery(""); }} placeholder="Search in Drive" aria-label="Search files" />
          </form>
          {google && (
            <>
              <select className={`${inputCls} !w-auto`} value={order} onChange={(e) => setOrder(e.target.value)} aria-label="Sort by">{SORTS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select>
              <div className="flex gap-1" role="group" aria-label="View">
                {(["list", "grid"] as const).map((v) => <button key={v} className={chip(view === v)} aria-pressed={view === v} onClick={() => setView(v)} aria-label={`${v} view`}>{v === "list" ? "☰" : "▦"}</button>)}
              </div>
              {trashed ? <Button kind="danger" onClick={() => setDialog({ kind: "empty" })} disabled={!rows?.length}>Empty trash</Button> : (
                <>
                  <div className="relative">
                    <Button kind="primary" onClick={() => setNewMenu((v) => !v)} aria-expanded={newMenu}>+ New</Button>
                    {newMenu && (
                      <div className="glass absolute right-0 z-20 mt-1 grid min-w-[180px] gap-0.5 rounded-btn p-1">
                        {(["folder", "doc", "sheet"] as const).map((k) => <button key={k} className="rounded-btn px-3 py-2 text-left text-[13px] hover:bg-white/[0.12]" onClick={() => { setNewMenu(false); setDialog({ kind: k }); }}>{NEW_LABEL[k]}</button>)}
                        <button className="rounded-btn px-3 py-2 text-left text-[13px] hover:bg-white/[0.12]" onClick={() => { setNewMenu(false); input.current?.click(); }}>Upload files</button>
                      </div>
                    )}
                  </div>
                  <input ref={input} type="file" multiple hidden onChange={(e) => void upload(e.target.files)} />
                </>
              )}
            </>
          )}
        </div>
        {google && (
          <div className="flex flex-wrap gap-1.5" role="group" aria-label="File type">
            {TYPES.map(([v, l]) => <button key={v} className={chip(type === v)} aria-pressed={type === v} onClick={() => setType(v)}>{l}</button>)}
          </div>
        )}
        {scope === "mydrive" && !query && (
          <nav className="flex flex-wrap items-center gap-1 text-[13px]" aria-label="Folder path">
            <button className="text-accent hover:underline" onClick={() => gotoCrumb(0)}>My Drive</button>
            {trail.map((t, i) => <span key={t.id}> › <button className="text-accent hover:underline" onClick={() => gotoCrumb(i + 1)}>{t.name}</button></span>)}
          </nav>
        )}
        {ok("upload") && <p className="text-[13px] text-muted" role="status">Uploading…</p>}
        {sel && google && (
          <div className="glass flex flex-wrap items-center gap-1.5 rounded-btn p-2 [&_button]:!h-8 [&_button]:!px-3 [&_button]:!text-[13px]" role="toolbar" aria-label={`Actions for ${sel.name}`}>
            <span className="max-w-[40%] truncate px-2 text-[13px] font-medium">{sel.name}</span>
            {trashed ? (
              <>
                <Button onClick={() => void call("files.restore", { id: sel.id }, "Restored").then(() => setSel(null))}>Restore</Button>
                <Button kind="danger" onClick={() => setDialog({ kind: "forever", file: sel })}>Delete forever</Button>
              </>
            ) : (
              <>
                <Button onClick={() => open(sel)}>{sel.isFolder ? "Open" : "Open in browser"}</Button>
                {!sel.isFolder && <Button disabled={ok("download")} onClick={() => void download(sel)}>Download</Button>}
                {(sel.kind === "doc" || sel.kind === "sheet") && <Button disabled={ok("download")} onClick={() => void download(sel, sel.kind === "doc" ? "docx" : "xlsx")}>{sel.kind === "doc" ? "Export DOCX" : "Export XLSX"}</Button>}
                <Button onClick={() => setDialog({ kind: "share", file: sel })}>Share</Button>
                <Button onClick={() => setDialog({ kind: "rename", file: sel })}>Rename</Button>
                <Button onClick={() => setDialog({ kind: "move", file: sel })}>Move</Button>
                {!sel.isFolder && <Button onClick={() => setDialog({ kind: "copy", file: sel })}>Make a copy</Button>}
                <Button onClick={() => void call("files.star", { id: sel.id, starred: !sel.starred }).then(() => setSel({ ...sel, starred: !sel.starred }))}>{sel.starred ? "Unstar" : "Star"}</Button>
                <Button onClick={() => setDetails((v) => !v)}>Details</Button>
                <Button kind="danger" onClick={() => setDialog({ kind: "trash", file: sel })}>Trash</Button>
              </>
            )}
          </div>
        )}
        {sel && !google && !sel.isFolder && (
          <div className="flex gap-2">
            {sel.link && <Button onClick={() => open(sel)}>Open</Button>}
            <Button disabled={ok("download")} onClick={() => void download(sel)}>Download</Button>
          </div>
        )}
        <div className={details && sel ? "grid gap-3 lg:grid-cols-[1fr_260px]" : ""}>
          <div className="min-w-0">
            {show === null ? <Empty>Loading…</Empty> : show.length === 0 ? <Empty>{trashed ? "Trash is empty" : query ? "No files match your search" : "No files here"}</Empty> : (
              <>
                <FileList rows={show} view={google ? view : "list"} selected={sel?.id ?? ""} onSelect={setSel} onOpen={open} />
                {next && <div className="p-2 text-center"><Button onClick={() => void more()}>Load more</Button></div>}
              </>
            )}
          </div>
          {details && sel && google && <DetailsPanel file={sel} onClose={() => setDetails(false)} />}
        </div>
      </div>

      {dialog && (dialog.kind === "folder" || dialog.kind === "doc" || dialog.kind === "sheet") && <NameDialog title={NEW_LABEL[dialog.kind]} initial={dialog.kind === "folder" ? "Untitled folder" : dialog.kind === "doc" ? "Untitled document" : "Untitled spreadsheet"} action="Create" onSubmit={(n) => void submitName(n)} onClose={() => setDialog(null)} />}
      {dialog?.kind === "rename" && dialogFile && <NameDialog title="Rename" initial={dialogFile.name} action="Rename" onSubmit={(n) => void submitName(n)} onClose={() => setDialog(null)} />}
      {dialog?.kind === "copy" && dialogFile && <NameDialog title="Make a copy" initial={`Copy of ${dialogFile.name}`} action="Copy" onSubmit={(n) => void submitName(n)} onClose={() => setDialog(null)} />}
      {dialog?.kind === "move" && dialogFile && <MoveDialog file={dialogFile} onClose={() => setDialog(null)} onMove={(to) => { setDialog(null); void call("files.move", { id: dialogFile.id, to }, "Moved").then(() => setSel(null)); }} />}
      {dialog?.kind === "share" && dialogFile && <ShareDialog file={dialogFile} onClose={() => setDialog(null)} />}
      <Confirm open={dialog?.kind === "trash" || dialog?.kind === "forever" || dialog?.kind === "empty"}
        title={dialog?.kind === "trash" ? "Move to trash?" : dialog?.kind === "empty" ? "Empty trash?" : "Delete forever?"}
        message={dialog?.kind === "trash" ? `"${dialogFile?.name}" can be restored from Trash.` : dialog?.kind === "empty" ? "Everything in Trash is deleted permanently." : `"${dialogFile?.name}" will be deleted permanently.`}
        confirmText={dialog?.kind === "trash" ? "Move to trash" : "Delete"} onConfirm={() => void confirmDelete()} onCancel={() => setDialog(null)} />
    </div>
  );
}
