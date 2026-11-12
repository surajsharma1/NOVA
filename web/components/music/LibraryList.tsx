"use client";
import Link from "next/link";
import { memo, useMemo, useState } from "react";
import { Empty, inputCls } from "../ui";
import type { Library, LibTrack } from "@/lib/types";

const mmss = (n: number) => `${Math.floor(n / 60)}:${String(Math.floor(n % 60)).padStart(2, "0")}`;

/** Round-cornered cover picture for a song (embedded cover or a picture in its folder); a letter tile when it has none. */
export function Thumb({ id, label, size = 40, className = "" }: { id: string; label: string; size?: number; className?: string }) {
  const [bad, setBad] = useState(false);
  const box = { width: size, height: size };
  return bad || !id
    ? <div style={box} className={`grid shrink-0 place-items-center rounded-btn bg-raised text-muted ${className}`} aria-hidden>{(label.trim()[0] ?? "♪").toUpperCase()}</div>
    // eslint-disable-next-line @next/next/no-img-element
    : <img src={`nova://art/${id}`} alt="" loading="lazy" style={box} onError={() => setBad(true)} className={`shrink-0 rounded-btn bg-raised object-cover ${className}`} />;
}

const Row = memo(function Row({ t, on, onPlay }: { t: LibTrack; on: boolean; onPlay: (id: string) => void }) {
  return (
    <button onClick={() => onPlay(t.id)} aria-current={on}
      className={`flex w-full cursor-pointer items-center gap-3 px-3 py-2 text-left transition-colors duration-150 [contain-intrinsic-size:56px] [content-visibility:auto] ${on ? "bg-accent/20" : "hover:bg-raised/60"}`}>
      <Thumb id={t.id} label={t.title} />
      <span className="min-w-0 flex-1">
        <span className="block truncate text-[14px] font-medium">{t.title}</span>
        <span className="block truncate text-[11px] text-muted">{[t.artist, t.album || t.folder].filter(Boolean).join(" · ") || t.ext.toUpperCase()}</span>
      </span>
      {t.length > 0 && <span className="font-mono text-[11px] text-muted">{mmss(t.length)}</span>}
    </button>
  );
});

/** The songs found in your music folders, with cover thumbnails and a search box. Clicking a song plays it. */
export function LibraryList({ lib, curId, onPlay, onRescan }: { lib: Library; curId: string; onPlay: (id: string) => void; onRescan: () => void }) {
  const [q, setQ] = useState("");
  const rows = useMemo(() => { const n = q.toLowerCase(); return lib.tracks.filter((t) => !n || `${t.title} ${t.artist} ${t.album} ${t.folder}`.toLowerCase().includes(n)); }, [lib.tracks, q]);
  return (
    <aside className="glass flex min-h-0 flex-col overflow-hidden rounded-card">
      <div className="shrink-0 border-b border-line/60 p-3">
        <div className="flex items-center gap-2 text-[12px] text-muted">
          <span className="min-w-0 flex-1 truncate">{lib.roots.length} folder{lib.roots.length === 1 ? "" : "s"} · {lib.tracks.length} songs</span>
          <Link href="/settings/#music" className="underline hover:text-ink">Folders…</Link>
          <button className="cursor-pointer underline hover:text-ink" onClick={onRescan}>Rescan</button>
        </div>
        <input className={`${inputCls} mt-2 !h-9`} placeholder={`Search ${lib.tracks.length} songs…`} value={q} onChange={(e) => setQ(e.target.value)} />
        {lib.scanning && <p className="mt-2 text-[11px] text-muted/80">Reading song details… {lib.indexed}/{lib.tracks.length}</p>}
      </div>
      <div className="min-h-0 flex-1 overflow-y-auto">
        {rows.length === 0
          ? <Empty className="!min-h-[20vh]" title={lib.tracks.length ? "No matches" : "No songs found"}>
              {lib.tracks.length ? `Nothing matches “${q}”.` : "NOVA looks for mp3, flac, m4a, ogg, opus, wav and more in your music folders and everything inside them."}</Empty>
          : rows.map((t) => <Row key={t.id} t={t} on={t.id === curId} onPlay={onPlay} />)}
      </div>
      {lib.truncated && <p className="shrink-0 border-t border-line/60 p-2 text-[11px] text-muted/80">Showing the first 20000 songs.</p>}
    </aside>
  );
}
