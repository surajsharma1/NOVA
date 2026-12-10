"use client";
import { Button } from "@/components/Button";

/** A bar at the bottom of the mail window: what just happened, and a way to take it back (archive, trash, a held send). */
export function UndoBar({ text, label = "Undo", onUndo, onDismiss }: { text: string; label?: string; onUndo: () => void; onDismiss: () => void }) {
  return (
    <div role="status" aria-live="polite" className="glass pointer-events-auto absolute bottom-4 left-1/2 z-30 flex -translate-x-1/2 items-center gap-3 rounded-full px-5 py-2 !bg-[#1b1e27]">
      <span>{text}</span>
      <Button className="!h-8 !px-4 !text-[12px]" onClick={onUndo} autoFocus={false}>{label}</Button>
      <button onClick={onDismiss} aria-label="Dismiss" className="text-muted hover:text-ink">✕</button>
    </div>
  );
}
