"use client";
import { useMemo } from "react";
import { webSearch } from "@/lib/web/searchData";
import { FloatWindow } from "./FloatWindow";

/** The demo's pretend browser: what opens when the assistant searches the web. Results are sample data. */
export function BrowserWindow({ query, onClose }: { query: string; onClose: () => void }) {
  const page = useMemo(() => webSearch(query), [query]);
  const url = `https://search.example/?q=${encodeURIComponent(query)}`;
  return (
    <FloatWindow title="Browser · search results (demo)" x={Math.max(8, Math.round(innerWidth / 2 - 330))} y={90} w={660} onClose={onClose}>
      <div className="flex items-center gap-2 border-b border-white/10 bg-black/25 px-3 py-2">
        <span className="flex gap-1 text-white/50" aria-hidden><i>←</i><i>→</i><i>⟳</i></span>
        <div className="min-w-0 flex-1 truncate rounded-full border border-white/15 bg-black/30 px-4 py-1 text-[12.5px] text-white/85"><span className="text-[#7ee0a1]">🔒</span> {url}</div>
      </div>
      <div className="max-h-[min(60vh,520px)] overflow-y-auto p-5">
        <p className="mb-3 text-[12px] text-white/55">About {(page.results.length * 1_240_000).toLocaleString()} results (0.31 seconds) · sample data</p>
        {page.answer && (
          <div className="mb-5 rounded-2xl border border-accent/40 bg-accent/10 p-4">
            <p className="text-[24px] font-bold">{page.answer.heading}</p>
            <p className="mt-1 text-[14px] leading-relaxed text-white/85">{page.answer.text}</p>
          </div>
        )}
        <ul className="grid gap-4">
          {page.results.map((r) => (
            <li key={r.url}>
              <p className="truncate text-[12px] text-white/55">{r.url}</p>
              <a href={r.url} onClick={(e) => e.preventDefault()} title="Demo result: not a real page" className="text-[16px] font-semibold text-[#9db4ff] hover:underline">{r.title}</a>
              <p className="mt-0.5 text-[13px] leading-relaxed text-white/70">{r.snippet}</p>
            </li>
          ))}
        </ul>
      </div>
      <p className="border-t border-white/10 px-4 py-2 text-[11px] text-white/55">On the desktop, NOVA opens the real search in your own browser and can read the results aloud.</p>
    </FloatWindow>
  );
}
