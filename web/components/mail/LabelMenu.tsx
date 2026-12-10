"use client";
import { useEffect, useRef, useState } from "react";
import { Button } from "@/components/Button";
import type { MailLabel, MailRow } from "@/lib/types";

/** A small menu of the user's own labels: tick to apply, untick to remove, on every selected conversation. */
export function LabelMenu({ labels, targets, onApply }: { labels: MailLabel[]; targets: MailRow[]; onApply: (add: string[], remove: string[]) => void }) {
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const away = (e: MouseEvent) => { if (!box.current?.contains(e.target as Node)) setOpen(false); };
    const esc = (e: KeyboardEvent) => { if (e.key === "Escape") setOpen(false); };
    document.addEventListener("mousedown", away); document.addEventListener("keydown", esc);
    return () => { document.removeEventListener("mousedown", away); document.removeEventListener("keydown", esc); };
  }, [open]);
  const mine = labels.filter((l) => l.kind === "label");
  if (!mine.length) return null;
  const state = (id: string) => (targets.every((t) => t.labels.includes(id)) ? "all" : targets.some((t) => t.labels.includes(id)) ? "some" : "none");

  return (
    <div className="relative" ref={box}>
      <Button className="!h-8 !px-3 !text-[12px]" aria-haspopup="menu" aria-expanded={open} onClick={() => setOpen((o) => !o)}>Labels</Button>
      {open && (
        <ul role="menu" aria-label="Apply labels" className="glass absolute right-0 top-9 z-30 max-h-64 w-52 overflow-y-auto rounded-btn p-1.5 !bg-[#1b1e27]">
          {mine.map((l) => {
            const s = state(l.id);
            return (
              <li key={l.id} role="none">
                <label className="flex cursor-pointer items-center gap-2 rounded-btn px-2 py-1.5 hover:bg-white/10">
                  <input type="checkbox" role="menuitemcheckbox" checked={s === "all"} ref={(el) => { if (el) el.indeterminate = s === "some"; }}
                    onChange={() => (s === "all" ? onApply([], [l.id]) : onApply([l.id], []))} className="accent-[var(--color-accent)]" />
                  <span className="truncate">{l.name}</span>
                </label>
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}
