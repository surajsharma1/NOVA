"use client";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api } from "@/lib/bridge";
import { bytes } from "@/lib/format";
import { useNotify, useToast } from "@/lib/toast";
import type { BrowseResult, DeleteResult, FileRow, LargestResult } from "@/lib/types";
import { Button } from "../Button";
import { Confirm } from "../Confirm";
import { Tag } from "../ui";

type Mode = "folders" | "largest";
const MIN_SIZES = [50, 100, 500, 1000];
const home = (p: string) => p.replace(/^\/home\/[^/]+/, "~");

/** Find what takes the space, then move it to the Trash or delete it for good. Only your home and data drives are reachable. */
export function FileExplorer({ onFreed }: { onFreed: () => void }) {
  const toast = useToast(), notify = useNotify();
  const [roots, setRoots] = useState<string[]>([]);
  const [mode, setMode] = useState<Mode>("folders");
  const [path, setPath] = useState<string | null>(null);
  const [minMb, setMinMb] = useState(100);
  const [browse, setBrowse] = useState<BrowseResult | null>(null);
  const [largest, setLargest] = useState<LargestResult | null>(null);
  const [busy, setBusy] = useState(false);
  const [sel, setSel] = useState<Set<string>>(new Set());
  const [confirm, setConfirm] = useState<null | "trash" | "permanent">(null);
  const latest = useRef(0);   // only the newest request may update the screen

  useEffect(() => { api<string[]>("storage.roots").then(setRoots).catch(toast); }, [toast]);

  const load = useCallback(async (m: Mode, p: string | null, min: number) => {
    const mine = ++latest.current;
    setBusy(true); setSel(new Set());
    try {
      if (m === "folders") { const r = await api<BrowseResult>("storage.browse", { path: p }); if (mine === latest.current) { setBrowse(r); setPath(r.path); } }
      else { const r = await api<LargestResult>("storage.largest", { path: p, minMb: min }); if (mine === latest.current) { setLargest(r); setPath(r.path); } }
    } catch (e) { if (mine === latest.current) toast(e); } finally { if (mine === latest.current) setBusy(false); }
  }, [toast]);

  const go = (m: Mode, p: string | null, min = minMb) => { setMode(m); setPath(p); void load(m, p, min); };
  const rows: FileRow[] = useMemo(() => mode === "folders" ? browse?.entries ?? []
    : (largest?.files ?? []).map((f) => ({ name: home(f.path), path: f.path, size: f.size, isDir: false })), [mode, browse, largest]);
  const selected = rows.filter((r) => sel.has(r.path));
  const selectedSize = selected.reduce((n, r) => n + r.size, 0);
  const total = mode === "folders" ? browse?.total ?? 0 : Math.max(...rows.map((r) => r.size), 1);
  const toggle = (p: string) => setSel((s) => { const n = new Set(s); if (n.has(p)) n.delete(p); else n.add(p); return n; });

  const remove = async (how: "trash" | "permanent") => {
    setConfirm(null);
    try {
      const r = await api<DeleteResult>("storage.delete", { paths: selected.map((x) => x.path), mode: how });
      if (r.done.length) notify(how === "trash" ? `${r.done.length} moved to the Trash (space is freed when you empty it)` : `Deleted ${r.done.length}, freed ${bytes(r.freed)}`);
      if (r.failed.length) toast(new Error(`${r.failed.length} not deleted: ${r.failed[0].reason}`));
      onFreed();
    } catch (e) { toast(e); }
    void load(mode, path, minMb);
  };

  return (
    <section className="glass grid gap-3 rounded-card p-5">
      <div className="flex flex-wrap items-center gap-2">
        <h2 className="flex-1 text-[16px] font-semibold">Find big files and folders</h2>
        {(["folders", "largest"] as const).map((m) => (
          <button key={m} aria-pressed={mode === m} disabled={busy} onClick={() => go(m, mode === m ? path : null)}
            className={`cursor-pointer rounded-full border px-3 py-1 text-[12px] transition-colors ${mode === m ? "border-accent bg-accent/25" : "border-white/15 bg-white/[0.06] hover:bg-white/[0.12]"}`}>
            {m === "folders" ? "Folders" : "Largest files"}</button>))}
      </div>
      <div className="flex flex-wrap items-center gap-2">
        {roots.map((r) => <Button key={r} className="!h-8 !px-3 !text-[12px]" disabled={busy} onClick={() => go(mode, r)}>{home(r)}</Button>)}
        {mode === "largest" && (
          <label className="flex items-center gap-2 text-[12px] text-muted">at least
            <select value={minMb} disabled={busy} onChange={(e) => { setMinMb(Number(e.target.value)); go("largest", path, Number(e.target.value)); }} className="glass h-8 rounded-btn px-2 text-ink">
              {MIN_SIZES.map((m) => <option key={m} value={m}>{m >= 1000 ? `${m / 1000} GB` : `${m} MB`}</option>)}
            </select></label>)}
        {busy && <span className="text-[12px] text-muted">Measuring…</span>}
      </div>

      {mode === "folders" && browse && (
        <div className="flex items-center gap-2 text-[13px]">
          <Button className="!h-8 !px-3 !text-[12px]" disabled={!browse.parent || busy} onClick={() => go("folders", browse.parent)}>↑ Up</Button>
          <span className="min-w-0 flex-1 truncate font-medium" title={browse.path}>{home(browse.path)}</span>
          <Tag>{bytes(browse.total)}</Tag>
        </div>)}
      {mode === "largest" && largest && !largest.complete && <p className="text-[12px] text-amber-400">The search stopped early to stay quick. Showing the biggest found so far; pick a smaller folder for a full answer.</p>}
      {rows.length === 0 && !busy && (browse || largest) && <p className="text-[13px] text-muted">{mode === "largest" ? "No files this large here." : "This folder is empty."}</p>}

      <div className="grid gap-0.5 text-[13px]">
        {rows.map((r) => (
          <div key={r.path} className="flex min-w-0 items-center gap-3 rounded-btn px-2 py-1 transition-colors duration-150 hover:bg-raised/60">
            <input type="checkbox" aria-label={`Select ${r.name}`} checked={sel.has(r.path)} onChange={() => toggle(r.path)} />
            <span className="w-20 shrink-0 text-right font-mono text-accent">{bytes(r.size)}</span>
            {mode === "folders" && <span className="h-1.5 w-24 shrink-0 overflow-hidden rounded-full bg-raised"><span className="block h-full rounded-full bg-accent/70" style={{ width: `${Math.max(2, Math.round((r.size / Math.max(total, 1)) * 100))}%` }} /></span>}
            {r.isDir
              ? <button className="min-w-0 flex-1 cursor-pointer truncate text-left font-medium hover:underline" disabled={busy} onClick={() => go("folders", r.path)}>{r.name}/</button>
              : <button className="min-w-0 flex-1 cursor-pointer truncate text-left text-muted hover:underline" title={`${r.path} — show in file manager`}
                  onClick={() => api("storage.openFolder", { path: r.path }).catch(toast)}>{r.name}</button>}
          </div>))}
      </div>
      {mode === "folders" && browse && browse.more > 0 && <p className="text-[12px] text-muted">{browse.more} smaller items not shown.</p>}

      {selected.length > 0 && (
        <div className="flex flex-wrap items-center gap-2 border-t border-line/60 pt-3">
          <span className="flex-1 text-[13px]">{selected.length} selected · {bytes(selectedSize)}</span>
          <Button onClick={() => setConfirm("trash")}>Move to Trash</Button>
          <Button kind="danger" onClick={() => setConfirm("permanent")}>Delete permanently</Button>
        </div>)}

      <Confirm open={confirm === "trash"} confirmText="Move to Trash" title="Move to the Trash?"
        message={`${selected.length} item(s), ${bytes(selectedSize)}. You can restore them from the Trash; the space is freed once the Trash is emptied.`}
        onConfirm={() => void remove("trash")} onCancel={() => setConfirm(null)} />
      <Confirm open={confirm === "permanent"} confirmText="Delete permanently" title="Delete for good?"
        message={`${selected.length} item(s), ${bytes(selectedSize)} will be removed and cannot be recovered. Keys, passwords and NOVA's own data are always protected.`}
        onConfirm={() => void remove("permanent")} onCancel={() => setConfirm(null)} />
    </section>
  );
}
