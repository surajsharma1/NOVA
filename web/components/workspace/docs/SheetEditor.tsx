"use client";
import { useCallback, useEffect, useState } from "react";
import { Button } from "@/components/Button";
import { Confirm } from "@/components/Confirm";
import { Empty, chip, inputCls } from "@/components/ui";
import { api } from "@/lib/bridge";
import { useNotify, useToast } from "@/lib/toast";
import type { FileRow } from "@/lib/workspace";
import { cellRef, parseWindow, quoteTab, windowText, type Window } from "./a1";
import { NameDialog } from "../files/NameDialog";
import { Grid } from "./Grid";
import type { SheetMeta, SheetTab } from "./types";

const DEFAULT_WINDOW: Window = { r0: 0, c0: 0, rows: 30, cols: 12 };
const fit = (w: Window, t: SheetTab): Window => ({ ...w, rows: Math.max(1, Math.min(w.rows, t.rows - w.r0 || w.rows)), cols: Math.max(1, Math.min(w.cols, t.cols - w.c0 || w.cols)) });

export function SheetEditor({ file, onRenamed }: { file: FileRow; onRenamed: (name: string) => void }) {
  const toast = useToast(), notify = useNotify();
  const [meta, setMeta] = useState<SheetMeta | null>(null), [tabId, setTabId] = useState<number | null>(null), [win, setWin] = useState<Window>(DEFAULT_WINDOW), [rangeText, setRangeText] = useState(windowText(DEFAULT_WINDOW));
  const [data, setData] = useState<{ values: string[][]; formulas: string[][] } | null>(null), [name, setName] = useState(file.name);
  const [tabDlg, setTabDlg] = useState<null | "add" | "rename">(null), [delTab, setDelTab] = useState<SheetTab | null>(null), [busy, setBusy] = useState(false);
  const tab = meta?.tabs.find((t) => t.id === tabId) ?? meta?.tabs[0] ?? null;

  const loadMeta = useCallback(() => api<SheetMeta>("sheets.meta", { id: file.id }).then((m) => { setMeta(m); setTabId((cur) => (m.tabs.some((t) => t.id === cur) ? cur : m.tabs[0]?.id ?? null)); return m; }).catch((e) => { toast(e); return null; }), [file.id, toast]);
  useEffect(() => { setMeta(null); setTabId(null); setName(file.name); setWin(DEFAULT_WINDOW); setRangeText(windowText(DEFAULT_WINDOW)); void loadMeta(); }, [file.id, file.name, loadMeta]);

  const w = tab ? fit(win, tab) : win;
  const loadGrid = useCallback(() => {
    if (!tab) return Promise.resolve();
    const range = `${quoteTab(tab.title)}!${windowText(w)}`;
    return Promise.all([api<string[][]>("sheets.read", { id: file.id, range }), api<string[][]>("sheets.read", { id: file.id, range, formulas: true })])
      .then(([values, formulas]) => setData({ values, formulas })).catch((e) => { setData({ values: [], formulas: [] }); toast(e); });
  }, [tab, w.r0, w.c0, w.rows, w.cols, file.id, toast]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { setData(null); void loadGrid(); }, [loadGrid]);

  const run = async (fn: () => Promise<unknown>, done = "", reload: "grid" | "meta" | "" = "") => {
    setBusy(true);
    try { await fn(); if (done) notify(done); if (reload === "meta") await loadMeta(); await loadGrid(); } catch (e) { toast(e); } finally { setBusy(false); }
  };
  const save = (r: number, c: number, value: string) => (tab ? run(() => api("sheets.write", { id: file.id, range: cellRef(tab.title, r, c), values: [[value]] }), "") : Promise.resolve());
  const goRange = () => { const p = parseWindow(rangeText); if (!p) return toast(new Error("Use a range like A1:H30 (up to 200 rows and 50 columns)")); setWin(p); };
  const grow = (dimension: "ROWS" | "COLUMNS") => tab && run(() => api("sheets.addDimension", { id: file.id, tab: tab.id, dimension, count: 1 }), dimension === "ROWS" ? "Row added" : "Column added", "meta");
  const submitTab = (title: string) => {
    const d = tabDlg; setTabDlg(null);
    if (d === "add") void run(async () => { const t = await api<SheetTab>("sheets.addTab", { id: file.id, title }); setTabId(t.id); }, "Tab added", "meta");
    else if (d === "rename" && tab && title !== tab.title) void run(() => api("sheets.renameTab", { id: file.id, tab: tab.id, title }), "Tab renamed", "meta");
  };
  const renameFile = async () => {
    const n = name.trim();
    if (!n || n === file.name) return;
    try { await api("files.rename", { provider: "google", id: file.id, name: n }); onRenamed(n); notify("Renamed"); } catch (e) { toast(e); setName(file.name); }
  };
  const csv = () => tab && run(async () => { const { path } = await api<{ path: string }>("files.export", { provider: "google", id: file.id, format: "csv", tab: quoteTab(tab.title) }); notify(`Saved to ${path}`); });

  return (
    <div className="grid gap-3">
      <div className="flex flex-wrap items-center gap-2">
        <input className={`${inputCls} min-w-[180px] flex-1 !font-semibold`} value={name} onChange={(e) => setName(e.target.value)} onBlur={() => void renameFile()} onKeyDown={(e) => e.key === "Enter" && e.currentTarget.blur()} aria-label="Spreadsheet name" />
        <Button disabled={busy || !tab} onClick={() => void csv()}>CSV</Button>
        {file.link && <Button onClick={() => void api("files.open", { url: file.link }).catch(toast)}>Open in browser</Button>}
      </div>
      {!meta ? <Empty>Loading…</Empty> : (
        <>
          <div className="flex flex-wrap items-center gap-1.5" role="tablist" aria-label="Sheet tabs">
            {meta.tabs.map((t) => <button key={t.id} role="tab" aria-selected={t.id === tab?.id} className={chip(t.id === tab?.id)} onClick={() => { setTabId(t.id); setWin(DEFAULT_WINDOW); setRangeText(windowText(DEFAULT_WINDOW)); }}>{t.title}</button>)}
            <button className={chip(false)} onClick={() => setTabDlg("add")} aria-label="Add tab" disabled={busy}>+</button>
            {tab && <><button className="px-2 text-[12px] text-muted hover:text-ink" onClick={() => setTabDlg("rename")}>Rename tab</button>{meta.tabs.length > 1 && <button className="px-2 text-[12px] text-danger hover:underline" onClick={() => setDelTab(tab)}>Delete tab</button>}</>}
          </div>
          <form className="flex flex-wrap items-center gap-2" onSubmit={(e) => { e.preventDefault(); goRange(); }}>
            <input className={`${inputCls} !w-[170px]`} value={rangeText} onChange={(e) => setRangeText(e.target.value)} aria-label="Range" placeholder="A1:H30" />
            <Button type="submit">Go</Button>
            <span className="flex-1" />
            <Button disabled={busy || !tab} onClick={() => void grow("ROWS")}>+ Row</Button>
            <Button disabled={busy || !tab} onClick={() => void grow("COLUMNS")}>+ Column</Button>
          </form>
          {data === null ? <Empty>Loading…</Empty> : <Grid values={data.values} formulas={data.formulas} r0={w.r0} c0={w.c0} rows={w.rows} cols={w.cols} onSave={save} />}
          <p className="text-[12px] text-muted">Click a cell to edit it. Start with = for a formula, for example =SUM(A1:A5).</p>
        </>
      )}
      {tabDlg && <NameDialog title={tabDlg === "add" ? "New tab" : "Rename tab"} initial={tabDlg === "add" ? `Sheet${(meta?.tabs.length ?? 0) + 1}` : tab?.title ?? ""} action={tabDlg === "add" ? "Add" : "Rename"} onSubmit={submitTab} onClose={() => setTabDlg(null)} />}
      <Confirm open={!!delTab} title="Delete this tab?" message={`"${delTab?.title}" and everything in it will be removed.`} confirmText="Delete tab" onCancel={() => setDelTab(null)}
        onConfirm={() => { const t = delTab; setDelTab(null); if (t) void run(() => api("sheets.deleteTab", { id: file.id, tab: t.id }), "Tab deleted", "meta"); }} />
    </div>
  );
}
