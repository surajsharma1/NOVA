"use client";
import type { ReactNode } from "react";

/** A centred glass dialog; Escape or a click on the backdrop closes it. */
export function Modal({ title, onClose, children, wide = false }: { title: string; onClose: () => void; children: ReactNode; wide?: boolean }) {
  return (
    <div className="fixed inset-0 z-40 grid place-items-center bg-black/60 p-3" onClick={onClose} onKeyDown={(e) => e.key === "Escape" && onClose()} role="dialog" aria-modal="true" aria-label={title}>
      <div className={`glass max-h-[90vh] w-full overflow-y-auto rounded-card p-5 ${wide ? "max-w-[560px]" : "max-w-[400px]"}`} onClick={(e) => e.stopPropagation()}>
        <div className="mb-3 flex items-center gap-3"><h2 className="min-w-0 flex-1 truncate text-[18px] font-bold">{title}</h2><button className="text-muted hover:text-ink" aria-label="Close" onClick={onClose}>✕</button></div>
        {children}
      </div>
    </div>
  );
}
