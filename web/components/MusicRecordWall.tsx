"use client";
import { useCallback, useEffect, useRef } from "react";

export type Track = { key: string; title: string; artist: string; art: string };

/* ---------- the song history (kept while NOVA is open) ----------
   Elisa does not share its queue, so NOVA learns the order from what it sees playing: Next/Previous walk along this
   list, and a song it has not seen yet is added after the current one. */
const REACH = 5;                                   // spines shown on each side of the playing record
const store: { hist: Track[]; ptr: number } = { hist: [], ptr: -1 };
function observe(t: Track) {
  const { hist } = store;
  if (hist[store.ptr]?.key === t.key) { hist[store.ptr] = { ...hist[store.ptr], ...t, art: t.art || hist[store.ptr].art }; return; }
  if (hist[store.ptr - 1]?.key === t.key) store.ptr--;
  else if (hist[store.ptr + 1]?.key === t.key) store.ptr++;
  else { hist.splice(store.ptr + 1); hist.push(t); store.ptr = hist.length - 1; if (hist.length > 60) { hist.shift(); store.ptr--; } }
}

const hueOf = (s: string) => { let h = 0; for (const c of s) h = (h * 31 + c.charCodeAt(0)) % 360; return h; };

const CSS = `
@keyframes nova-spin{to{transform:rotate(360deg)}}
.rw-disc{animation:nova-spin 2.6s linear infinite}
@media (prefers-reduced-motion:reduce){.rw-disc{animation:none}}
`;

const ico = (d: string) => (
  <svg viewBox="0 0 24 24" className="h-5 w-5" fill="currentColor" aria-hidden><path d={d} /></svg>
);

function Sleeve({ art, playing, hue }: { art: string; playing: boolean; hue: number }) {
  return (
    <div className="relative h-[200px] w-[290px] shrink-0" aria-hidden>
      {/* vinyl slides out from behind the sleeve */}
      <div className="absolute left-[90px] top-[10px] h-[180px] w-[180px] transition-transform duration-700" style={{ transform: playing ? "translateX(18px)" : "translateX(0)" }}>
        <div className="rw-disc h-full w-full rounded-full"
          style={{ animationPlayState: playing ? "running" : "paused",
            background: "repeating-radial-gradient(circle at 50% 50%,#101014 0 2px,#1b1b22 2px 3px),conic-gradient(from 0deg,rgba(255,255,255,.0),rgba(255,255,255,.16),rgba(255,255,255,0) 30%,rgba(255,255,255,.12) 55%,rgba(255,255,255,0) 80%)",
            backgroundBlendMode: "screen", boxShadow: "0 10px 30px rgba(0,0,0,.6), inset 0 0 0 1px rgba(255,255,255,.08)" }}>
          <div className="absolute left-1/2 top-1/2 h-[62px] w-[62px] -translate-x-1/2 -translate-y-1/2 overflow-hidden rounded-full" style={{ background: `hsl(${hue} 60% 40%)` }}>
            {art && <img src={art} alt="" className="h-full w-full object-cover" />}
            <div className="absolute left-1/2 top-1/2 h-2.5 w-2.5 -translate-x-1/2 -translate-y-1/2 rounded-full bg-[#0b0b0f]" />
          </div>
        </div>
      </div>
      {/* sleeve */}
      <div className="absolute left-0 top-0 h-[200px] w-[200px] overflow-hidden rounded-[6px]"
        style={{ background: `linear-gradient(135deg,hsl(${hue} 55% 30%),#0d0f18)`, boxShadow: "0 14px 34px rgba(0,0,0,.6), inset 0 0 0 1px rgba(255,255,255,.14)" }}>
        {art ? <img src={art} alt="" className="h-full w-full object-cover" />
          : <svg viewBox="0 0 24 24" className="m-auto mt-[70px] h-[60px] w-[60px] text-white/70" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round"><path d="M9 18V5l11-2v13" /><circle cx="6.5" cy="18" r="2.5" /><circle cx="17.5" cy="16" r="2.5" /></svg>}
        <div className="pointer-events-none absolute inset-0" style={{ background: "linear-gradient(120deg,rgba(255,255,255,.18),transparent 40%)" }} />
      </div>
      {/* tonearm */}
      <svg viewBox="0 0 60 200" className="absolute right-0 top-0 h-[200px] w-[44px] origin-[75%_12%] transition-transform duration-700" style={{ transform: `rotate(${playing ? 14 : -10}deg)` }}>
        <circle cx="45" cy="22" r="11" fill="#2a2c38" stroke="#5a5e74" /><circle cx="45" cy="22" r="4" fill="#9aa0b8" />
        <path d="M45 22 L40 150 L28 178" fill="none" stroke="#c9cde0" strokeWidth="4" strokeLinecap="round" strokeLinejoin="round" />
        <rect x="19" y="174" width="16" height="9" rx="2" fill="#e6e8ee" transform="rotate(-18 27 178)" />
      </svg>
    </div>
  );
}

export type ShelfItem = { key: string; title: string; artist: string; id?: string };

function Spine({ t, now, onGo }: { t: ShelfItem; now: boolean; onGo: () => void }) {
  const hue = hueOf(t.key);
  const h = 112 + (hueOf(t.key + "h") % 5) * 9;          // books differ a little in height
  return (
    <button onClick={onGo} data-now={now} aria-current={now} aria-label={`${t.title}${t.artist ? `, ${t.artist}` : ""}`} title={`${t.title}${t.artist ? ` — ${t.artist}` : ""}`}
      className="relative shrink-0 cursor-pointer self-end overflow-hidden rounded-t-[4px] transition-all duration-500"
      style={{ width: now ? 40 : 32, height: now ? 158 : h, marginBottom: now ? 6 : 0,
        background: `linear-gradient(90deg,hsl(${hue} 55% 38% / .92),hsl(${hue} 60% 22% / .92))`,
        boxShadow: now ? `0 0 0 2px hsl(${hue} 90% 78% / .9), 0 12px 24px rgba(0,0,0,.55), inset 0 1px 0 rgba(255,255,255,.5)` : "inset 0 0 0 1px rgba(255,255,255,.16), inset 0 1px 0 rgba(255,255,255,.35), 0 4px 10px rgba(0,0,0,.4)" }}>
      <span className="pointer-events-none absolute inset-0" style={{ background: "linear-gradient(100deg,rgba(255,255,255,.28),transparent 38%,rgba(0,0,0,.25))" }} />
      <span className="absolute inset-x-0 top-2 mx-auto block max-h-[90%] overflow-hidden whitespace-nowrap text-[10.5px] font-semibold uppercase tracking-[.14em] text-white"
        style={{ writingMode: "vertical-rl", transform: "rotate(180deg)", width: "1.2em", textOverflow: "ellipsis", textShadow: "0 1px 2px rgba(0,0,0,.7)" }}>{t.title}</span>
    </button>
  );
}

/** The record wall: the playing record's sleeve and spinning vinyl above a shelf of song "books".
 *  With `items` (the songs in your folder) every song is on the shelf and a click plays it; without, the shelf is the
 *  songs NOVA has seen the system player play, and a click walks there with Next / Previous. */
export function MusicRecordWall({ track, playing, art, items, curKey, onPlayItem, onNext, onPrev }: {
  track: Track | null; playing: boolean; art: string; items?: ShelfItem[]; curKey?: string;
  onPlayItem?: (it: ShelfItem) => unknown; onNext: () => unknown; onPrev: () => unknown;
}) {
  if (track && !items) observe(track);
  const shelf = useRef<HTMLDivElement>(null);
  const step = useCallback(async (d: number) => {
    const go = d > 0 ? onNext : onPrev;
    for (let i = 0; i < Math.abs(d); i++) { await go(); if (i < Math.abs(d) - 1) await new Promise((r) => setTimeout(r, 350)); }
  }, [onNext, onPrev]);

  const list: ShelfItem[] = items ?? store.hist.map((t) => ({ key: t.key, title: t.title, artist: t.artist }));
  const nowKey = items ? (curKey ?? "") : (store.hist[store.ptr]?.key ?? "");
  const nowIdx = list.findIndex((t) => t.key === nowKey);

  useEffect(() => {                                   // keep the playing book in view
    const el = shelf.current?.querySelector<HTMLElement>('[data-now="true"]');
    if (el && shelf.current) shelf.current.scrollTo({ left: el.offsetLeft - shelf.current.clientWidth / 2 + el.clientWidth / 2, behavior: "smooth" });
  }, [nowKey, list.length]);

  const cur = track ?? null;
  const hue = hueOf(nowKey || "x");
  return (
    <div className="relative flex min-h-0 flex-col" role="group" aria-label="Songs" style={{ colorScheme: "dark" }}>
      <style>{CSS}</style>
      <div className="flex flex-wrap items-end gap-x-8 gap-y-3 px-6 pt-5">
        <Sleeve art={art} playing={playing} hue={hue} />
        <div className="min-w-[200px] flex-1 pb-3" style={{ textShadow: "0 1px 3px rgba(0,0,0,.8)" }}>
          <div className="text-[11px] font-semibold uppercase tracking-[.2em] text-white/70">{cur ? (playing ? "Now playing" : "Paused") : "Pick a song"} · Side A</div>
          <div className="mt-1 line-clamp-2 text-[32px] font-extrabold uppercase leading-[1.04] tracking-tight text-white">{cur?.title || "Nothing playing"}</div>
          <div className="mt-1 truncate text-[14px] text-white/80">{cur?.artist || "—"}</div>
        </div>
      </div>
      <div ref={shelf} className="mt-3 flex items-end gap-[5px] overflow-x-auto overflow-y-hidden px-6 pt-2 [scrollbar-width:none]" aria-label="Shelf">
        {list.length === 0 && <p className="pb-3 text-[13px] text-white/60">Songs you play will line up here.</p>}
        {list.map((t, i) => <Spine key={t.key + i} t={t} now={i === nowIdx} onGo={() => (items ? onPlayItem?.(t) : void step(i - (nowIdx < 0 ? 0 : nowIdx)))} />)}
      </div>
      <div className="mx-4 h-[9px] rounded-b-[3px] bg-gradient-to-b from-white/30 to-white/5" style={{ boxShadow: "0 8px 18px rgba(0,0,0,.5)" }} />
    </div>
  );
}
