"use client";
import { useRef, useState, type ReactNode } from "react";

/** A glass window that floats above everything and can be dragged by its title bar. */
export function FloatWindow({ title, x, y, w, onClose, children }: { title: string; x: number; y: number; w: number; onClose: () => void; children: ReactNode }) {
  const [pos, setPos] = useState({ x, y });
  const drag = useRef<{ dx: number; dy: number } | null>(null);
  const down = (e: React.PointerEvent) => { drag.current = { dx: e.clientX - pos.x, dy: e.clientY - pos.y }; (e.target as HTMLElement).setPointerCapture(e.pointerId); };
  const move = (e: React.PointerEvent) => { const d = drag.current; if (d) setPos({ x: Math.max(0, Math.min(innerWidth - 80, e.clientX - d.dx)), y: Math.max(0, Math.min(innerHeight - 60, e.clientY - d.dy)) }); };
  return (
    <section className="glass fixed z-[70] overflow-hidden rounded-[22px] shadow-[0_24px_60px_rgba(0,0,0,.55)]" style={{ left: pos.x, top: pos.y, width: Math.min(w, innerWidth - 16) }} aria-label={title}>
      <header onPointerDown={down} onPointerMove={move} onPointerUp={() => { drag.current = null; }} className="flex cursor-grab touch-none items-center gap-2 border-b border-white/10 px-4 py-2.5 active:cursor-grabbing">
        <span className="h-2 w-2 rounded-full bg-accent shadow-[0_0_8px_#7c5cff]" />
        <h2 className="flex-1 text-[13px] font-semibold tracking-wide">{title}</h2>
        <button aria-label={`Close ${title}`} onClick={onClose} className="grid h-6 w-6 cursor-pointer place-items-center rounded-full text-white/70 hover:bg-white/15">✕</button>
      </header>
      {children}
    </section>
  );
}
