"use client";
import { useCallback, useEffect, useState } from "react";
import { api } from "@/lib/bridge";
import { useToast } from "@/lib/toast";
import { Button } from "../Button";
import { FolderPicker } from "../FolderPicker";
import type { Library } from "@/lib/types";

type Found = { path: string; songs: number };

/** Settings for NOVA's own music player: the folders it always searches (and everything inside them). */
export function MusicFolders() {
  const toast = useToast();
  const [lib, setLib] = useState<Library | null>(null);
  const [found, setFound] = useState<Found[] | null>(null);
  const [busy, setBusy] = useState(false);
  const [pick, setPick] = useState(false);
  const load = useCallback(() => api<Library>("music.library.get").then(setLib).catch(toast), [toast]);
  useEffect(() => { void load(); }, [load]);
  useEffect(() => { if (!lib?.scanning) return; const t = setInterval(load, 1500); return () => clearInterval(t); }, [lib?.scanning, load]);

  const edit = (method: string, path?: string) => api<Library>(method, path ? { path } : {}).then((l) => { setLib(l); setFound((f) => f && f.filter((x) => !l.roots.includes(x.path))); }).catch(toast);
  const search = () => { setBusy(true); api<Found[]>("music.library.discover").then(setFound).catch(toast).finally(() => setBusy(false)); };
  const home = (p: string) => p.replace(/^\/home\/[^/]+/, "~");

  return (
    <section id="music" className="glass grid gap-3 rounded-card p-5 lg:col-span-2">
      <h2 className="text-[16px] font-semibold">Music folders</h2>
      <p className="text-[13px] text-muted">NOVA’s own player always searches these folders (and every folder inside them) when it starts, and plays what it finds — mp3, flac, m4a, ogg, opus, wav and more, with cover pictures.</p>
      {lib && lib.roots.length === 0 && <p className="text-[13px] text-muted">No folders yet. Add one, or let NOVA look for music on this computer.</p>}
      <ul className="grid gap-1.5">
        {lib?.roots.map((r) => (
          <li key={r} className="flex items-center gap-2 rounded-btn border border-line/60 px-3 py-1.5">
            <span className="min-w-0 flex-1 truncate" title={r}>{home(r)}</span>
            <Button className="!h-8 !px-3 !text-[12px]" onClick={() => edit("music.library.removeRoot", r)}>Remove</Button>
          </li>))}
      </ul>
      <div className="flex flex-wrap items-center gap-2">
        <Button kind="primary" onClick={() => setPick(true)}>Add folder…</Button>
        <Button disabled={busy} onClick={search}>{busy ? "Searching…" : "Find music for me"}</Button>
        <Button onClick={() => edit("music.library.rescan")}>Rescan now</Button>
        {lib && <span className="text-[12px] text-muted">{lib.tracks.length} songs{lib.scanning ? ` · reading details ${lib.indexed}/${lib.tracks.length}` : ""}</span>}
      </div>
      {lib?.error && <p className="text-[13px] text-danger">{lib.error}</p>}
      {found && (found.length === 0
        ? <p className="text-[13px] text-muted">Nothing new found in your home folder or connected drives.</p>
        : <ul className="grid gap-1.5">
            {found.map((f) => (
              <li key={f.path} className="flex items-center gap-2 text-[13px]">
                <span className="min-w-0 flex-1 truncate" title={f.path}>{home(f.path)} <span className="text-muted">· {f.songs}+ songs</span></span>
                <Button className="!h-8 !px-3 !text-[12px]" onClick={() => edit("music.library.addRoot", f.path)}>Add</Button>
              </li>))}
          </ul>)}
      <FolderPicker open={pick} title="Add a music folder" onClose={() => setPick(false)} onPick={(p) => { setPick(false); void edit("music.library.addRoot", p); }} />
    </section>
  );
}
