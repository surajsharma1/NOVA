"use client";
import { useCallback, useEffect, useState } from "react";
import { Button } from "@/components/Button";
import { Empty, chip, inputCls, rowCls } from "@/components/ui";
import { api } from "@/lib/bridge";
import { useNotify, useToast } from "@/lib/toast";
import type { FileRow } from "@/lib/workspace";
import { DocEditor } from "./docs/DocEditor";
import { SheetEditor } from "./docs/SheetEditor";
import { NameDialog } from "./files/NameDialog";
import { when } from "./files/util";

type Page = { files: FileRow[]; next: string };
type Kind = "docs" | "sheets";
const ORDERS = [["modified", "Last modified"], ["name", "Name"]] as const;

export function DocsTab() {
  const toast = useToast(), notify = useNotify();
  const [kind, setKind] = useState<Kind>("docs"), [rows, setRows] = useState<FileRow[] | null>(null), [open, setOpen] = useState<FileRow | null>(null);
  const [q, setQ] = useState(""), [query, setQuery] = useState(""), [order, setOrder] = useState("modified"), [next, setNext] = useState(""), [creating, setCreating] = useState(false);

  const load = useCallback(() => {
    setRows(null);
    return api<Page>("files.list", { provider: "google", kind, query, order }).then((r) => { setRows(r.files); setNext(r.next); }).catch((e) => { setRows([]); toast(e); });
  }, [kind, query, order, toast]);
  useEffect(() => { setOpen(null); }, [kind]);
  useEffect(() => { void load(); }, [load]);

  const more = () => api<Page>("files.list", { provider: "google", kind, query, order, page: next }).then((r) => { setRows((l) => [...(l ?? []), ...r.files]); setNext(r.next); }).catch(toast);
  const create = async (name: string) => {
    setCreating(false);
    try {
      const f = await api<{ id: string; name: string }>(kind === "docs" ? "docs.create" : "sheets.create", { name });
      notify("Created");
      setOpen({ id: f.id, name: f.name, kind: kind === "docs" ? "doc" : "sheet", isFolder: false, modified: new Date().toISOString(), size: 0, link: kind === "docs" ? `https://docs.google.com/document/d/${f.id}/edit` : `https://docs.google.com/spreadsheets/d/${f.id}/edit` });
      void load();
    } catch (e) { toast(e); }
  };
  const renamed = (name: string) => { setOpen((o) => (o ? { ...o, name } : o)); setRows((l) => l && open ? l.map((r) => (r.id === open.id ? { ...r, name } : r)) : l); };

  return (
    <div className="grid gap-3">
      <div className="flex flex-wrap items-center gap-2">
        {(["docs", "sheets"] as const).map((k) => <button key={k} aria-pressed={kind === k} onClick={() => setKind(k)} className={chip(kind === k)}>{k === "docs" ? "Documents" : "Spreadsheets"}</button>)}
        <span className="flex-1" />
        {!open && <Button kind="primary" onClick={() => setCreating(true)}>{kind === "docs" ? "+ New document" : "+ New spreadsheet"}</Button>}
      </div>
      {open ? (
        <>
          <div><Button onClick={() => { setOpen(null); void load(); }}>‹ Back</Button></div>
          {kind === "docs" ? <DocEditor file={open} onRenamed={renamed} /> : <SheetEditor file={open} onRenamed={renamed} />}
        </>
      ) : (
        <>
          <div className="flex flex-wrap gap-2">
            <form className="min-w-[160px] flex-1" onSubmit={(e) => { e.preventDefault(); setQuery(q.trim()); }}>
              <input className={inputCls} value={q} onChange={(e) => { setQ(e.target.value); if (!e.target.value) setQuery(""); }} placeholder={kind === "docs" ? "Search documents" : "Search spreadsheets"} aria-label="Search" />
            </form>
            <select className={`${inputCls} !w-auto`} value={order} onChange={(e) => setOrder(e.target.value)} aria-label="Sort by">{ORDERS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select>
          </div>
          {rows === null ? <Empty>Loading…</Empty> : rows.length === 0 ? <Empty>{query ? "Nothing matches" : "Nothing here yet"}</Empty> : (
            <ul className="grid gap-1">
              {rows.map((r) => <li key={r.id}><button className={`${rowCls} flex items-center gap-3`} onClick={() => setOpen(r)}><span aria-hidden>{kind === "docs" ? "📄" : "📊"}</span><span className="min-w-0 flex-1 truncate">{r.name}</span><span className="text-[12px] text-muted">{when(r.modified)}</span></button></li>)}
              {next && <li className="p-2 text-center"><Button onClick={() => void more()}>Load more</Button></li>}
            </ul>
          )}
        </>
      )}
      {creating && <NameDialog title={kind === "docs" ? "New document" : "New spreadsheet"} initial={kind === "docs" ? "Untitled document" : "Untitled spreadsheet"} action="Create" onSubmit={(n) => void create(n)} onClose={() => setCreating(false)} />}
    </div>
  );
}
