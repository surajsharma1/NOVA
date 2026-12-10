"use client";
import { useState } from "react";
import { bytes, type DriveFile } from "@/lib/workspace";
import { fileIcon, when } from "./util";

type Props = { rows: DriveFile[]; view: "list" | "grid"; selected: string; onSelect: (f: DriveFile) => void; onOpen: (f: DriveFile) => void };

function Thumb({ f }: { f: DriveFile }) {
  const [bad, setBad] = useState(false);
  return f.thumbnail && !bad
    // eslint-disable-next-line @next/next/no-img-element
    ? <img src={f.thumbnail} alt="" referrerPolicy="no-referrer" loading="lazy" onError={() => setBad(true)} className="h-full w-full object-cover" />
    : <span className="text-[34px]" aria-hidden>{fileIcon(f)}</span>;
}

export function FileList({ rows, view, selected, onSelect, onOpen }: Props) {
  const act = (f: DriveFile) => ({
    onClick: () => onSelect(f), onDoubleClick: () => onOpen(f), "aria-pressed": selected === f.id,
    onKeyDown: (e: React.KeyboardEvent) => { if (e.key === "Enter") onOpen(f); },
  });
  const ring = (f: DriveFile) => (selected === f.id ? "border-accent bg-accent/20" : "border-white/10 hover:bg-white/[0.12]");
  if (view === "grid") {
    return (
      <ul className="grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-cols-4">
        {rows.map((f) => (
          <li key={f.id}>
            <button {...act(f)} className={`glass w-full overflow-hidden rounded-card border text-left transition-colors ${ring(f)}`}>
              <div className="grid h-[88px] place-items-center overflow-hidden bg-white/[0.05]"><Thumb f={f} /></div>
              <div className="flex items-center gap-1.5 px-3 py-2 text-[13px]"><span aria-hidden>{fileIcon(f)}</span><span className="min-w-0 flex-1 truncate">{f.name}</span>{f.starred && <span aria-label="Starred">⭐</span>}</div>
            </button>
          </li>
        ))}
      </ul>
    );
  }
  return (
    <ul className="grid gap-1">
      {rows.map((f) => (
        <li key={f.id}>
          <button {...act(f)} className={`glass flex w-full items-center gap-3 rounded-btn border px-4 py-2.5 text-left transition-colors ${ring(f)}`}>
            <span aria-hidden>{fileIcon(f)}</span>
            <span className="min-w-0 flex-1 truncate">{f.name}</span>
            {f.starred && <span aria-label="Starred">⭐</span>}
            {f.shared && <span className="hidden text-[12px] text-muted sm:inline" aria-label="Shared">👥</span>}
            <span className="hidden w-[96px] text-right text-[12px] text-muted sm:inline">{when(f.modified)}</span>
            <span className="hidden w-[70px] text-right text-[12px] text-muted sm:inline">{bytes(f.size)}</span>
          </button>
        </li>
      ))}
    </ul>
  );
}
