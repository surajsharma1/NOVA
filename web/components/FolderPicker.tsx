"use client";
import { AnimatePresence, motion } from "framer-motion";
import { useCallback, useEffect, useRef, useState } from "react";
import { Button } from "@/components/Button";
import { Empty, inputCls } from "@/components/ui";
import { api } from "@/lib/bridge";
import { useToast } from "@/lib/toast";

type Listing = { path: string; parent: string | null; folders: { name: string; path: string }[]; files?: { name: string; path: string; size: number }[]; fileCount: number; places: { name: string; path: string }[] };
type Hit = { name: string; path: string; where: string };

/** In-app folder chooser: click through folders or search by name — no typing or pasting of paths. */
export function FolderPicker({ open, start, title = "Choose a folder", onPick, onClose, files = false, onPickFiles, pickLabel, option, z = "z-50" }: {
  open: boolean; start?: string; title?: string; onPick: (path: string) => void; onClose: () => void;
  /** files mode: also list files with checkboxes; onPickFiles gets the ticked ones, onPick still gets "this whole folder" */
  files?: boolean; onPickFiles?: (paths: string[]) => void; pickLabel?: string;
  option?: { label: string; checked: boolean; onChange: (v: boolean) => void };
  /** stacking class, so the picker can open above other full-screen layers (e.g. the vault) */
  z?: string;
}) {
  const toast = useToast();
  const [list, setList] = useState<Listing | null>(null);
  const [query, setQuery] = useState("");
  const [hits, setHits] = useState<Hit[] | null>(null);
  const [hidden, setHidden] = useState(false);
  const [busy, setBusy] = useState(false);
  const [ticked, setTicked] = useState<string[]>([]);
  const seq = useRef(0);

  const go = useCallback(async (path: string, showHidden = hidden) => {
    try {
      const l = await api<Listing>("fs.list", { path, hidden: showHidden, files });
      setList(l); setQuery(""); setHits(null);
    } catch (e) { toast(e); }
  }, [hidden, toast, files]);

  useEffect(() => { if (open) { setTicked([]); void go(start || "", false); } /* eslint-disable-next-line react-hooks/exhaustive-deps */ }, [open]);

  useEffect(() => {
    if (!open || !list) return;
    if (!query.trim()) { setHits(null); return; }
    const mine = ++seq.current;
    setBusy(true);
    const t = setTimeout(() => {
      api<{ results: Hit[] }>("fs.search", { query, path: list.path, hidden })
        .then((r) => { if (mine === seq.current) setHits(r.results); })
        .catch(toast).finally(() => { if (mine === seq.current) setBusy(false); });
    }, 250);
    return () => clearTimeout(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [query]);

  const crumbs = list ? list.path.split("/").filter(Boolean) : [];
  const home = list?.places[0]?.path ?? "";
  const row = "flex w-full cursor-pointer items-center gap-2 rounded-btn px-3 py-2 text-left hover:bg-raised/80";

  return (
    <AnimatePresence>
      {open && (
        <motion.div className={`fixed inset-0 ${z} grid place-items-center bg-black/60`} onClick={onClose}
          initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} transition={{ duration: 0.15 }}
          onKeyDown={(e) => e.key === "Escape" && onClose()}>
          <motion.div className="glass flex h-[560px] w-[760px] max-w-[94vw] flex-col gap-3 rounded-card p-5" onClick={(e) => e.stopPropagation()}
            initial={{ scale: 0.96, y: 8 }} animate={{ scale: 1, y: 0 }} exit={{ scale: 0.97 }} transition={{ duration: 0.15 }}>
            <div className="flex items-center gap-3">
              <h2 className="flex-1 text-[18px] font-bold">{title}</h2>
              <label className="flex cursor-pointer items-center gap-1.5 text-[12px] text-muted">
                <input type="checkbox" checked={hidden} onChange={(e) => { setHidden(e.target.checked); if (list) void go(list.path, e.target.checked); }} />Show hidden folders</label>
            </div>
            <input autoFocus className={inputCls} value={query} placeholder="Search folders by name inside the folder below…" onChange={(e) => setQuery(e.target.value)} />
            <div className="flex flex-wrap items-center gap-1 text-[13px]">
              {list?.parent && <button className="mr-1 cursor-pointer rounded px-2 py-0.5 text-muted hover:bg-raised hover:text-ink" onClick={() => go(list.parent!)} title="Go up one folder">↑ Up</button>}
              {home && list && list.path.startsWith(home) ? (<>
                <button className="cursor-pointer text-accent hover:underline" onClick={() => go(home)}>Home</button>
                {list.path.slice(home.length).split("/").filter(Boolean).map((c, i, a) => (
                  <span key={i} className="flex items-center gap-1"><span className="text-muted">/</span>
                    <button className="cursor-pointer hover:underline" onClick={() => go(home + "/" + a.slice(0, i + 1).join("/"))}>{c}</button></span>))}
              </>) : crumbs.map((c, i) => <span key={i} className="text-muted">/ {c} </span>)}
            </div>
            <div className="flex min-h-0 flex-1 gap-3">
              <div className="flex w-[150px] shrink-0 flex-col gap-0.5 overflow-y-auto border-r border-line pr-2">
                <span className="mb-1 text-[11px] uppercase tracking-wider text-muted">Places</span>
                {list?.places.map((p) => <button key={p.path} className={`${row} !py-1.5 text-[13px]`} onClick={() => go(p.path)}>📁 <span className="truncate">{p.name}</span></button>)}
              </div>
              <div className="min-h-0 flex-1 overflow-y-auto">
                {hits ? (
                  hits.length === 0 ? <Empty className="!min-h-[10vh] !py-3">{busy ? "Searching…" : "No folder with that name here. Try a shorter word."}</Empty> :
                    hits.map((h) => (
                      <button key={h.path} className={row} onClick={() => go(h.path)} onDoubleClick={() => onPick(h.path)} title="Click to open, double-click to choose">
                        <span>📁</span><span className="min-w-0 flex-1"><span className="block truncate">{h.name}</span>
                          <span className="block truncate text-[11px] text-muted">{h.where.replace(home, "~")}</span></span></button>))
                ) : (
                  <>
                    {list?.folders.length === 0 && <p className="p-3 text-muted">No folders inside this one{list.fileCount ? ` (${list.fileCount} file${list.fileCount > 1 ? "s" : ""})` : ""}. You can still choose it.</p>}
                    {list?.folders.map((f) => <button key={f.path} className={row} onClick={() => go(f.path)}><span>📁</span><span className="truncate">{f.name}</span></button>)}
                    {files && list?.files?.map((f) => (
                      <label key={f.path} className={row}>
                        <input type="checkbox" checked={ticked.includes(f.path)} onChange={(e) => setTicked((t) => (e.target.checked ? [...t, f.path] : t.filter((x) => x !== f.path)))} />
                        <span className="min-w-0 flex-1 truncate">{f.name}</span>
                        <span className="text-[11px] text-muted">{f.size < 1048576 ? `${Math.max(1, Math.round(f.size / 1024))} KB` : `${(f.size / 1048576).toFixed(1)} MB`}</span>
                      </label>))}
                    {files && list?.files?.length === 0 && list.folders.length === 0 && <p className="p-3 text-muted">This folder is empty.</p>}
                  </>
                )}
              </div>
            </div>
            {option && <label className="flex cursor-pointer items-center gap-2 text-[13px]"><input type="checkbox" checked={option.checked} onChange={(e) => option.onChange(e.target.checked)} />{option.label}</label>}
            <div className="flex items-center gap-2">
              <p className="min-w-0 flex-1 truncate text-[12px] text-muted">{files ? "In" : "Selected"}: <b className="text-ink">{list?.path.replace(home, "~") ?? "…"}</b></p>
              <Button onClick={onClose}>Cancel</Button>
              {files && (
                <Button kind="primary" disabled={ticked.length === 0} onClick={() => onPickFiles?.(ticked)}>
                  {ticked.length ? `Add ${ticked.length} file${ticked.length > 1 ? "s" : ""}` : "Tick files to add"}</Button>)}
              <Button kind={files ? "ghost" : "primary"} disabled={!list} onClick={() => list && onPick(list.path)}>{pickLabel ?? (files ? "Add this whole folder" : "Choose this folder")}</Button>
            </div>
          </motion.div>
        </motion.div>
      )}
    </AnimatePresence>
  );
}

/** A text box plus a Browse… button. Typing still works; browsing is just easier. */
export function PathField({ value, onChange, placeholder }: { value: string; onChange: (v: string) => void; placeholder?: string }) {
  const [open, setOpen] = useState(false);
  return (
    <div className="flex gap-2">
      <input className={inputCls} value={value} placeholder={placeholder ?? "Choose a folder…"} onChange={(e) => onChange(e.target.value)} />
      <Button onClick={() => setOpen(true)} className="shrink-0">Browse…</Button>
      <FolderPicker open={open} start={value.startsWith("/") || value.startsWith("~") ? value : ""} onPick={(p) => { onChange(p); setOpen(false); }} onClose={() => setOpen(false)} />
    </div>
  );
}
