"use client";
import { useEffect, useRef } from "react";

export type Shortcuts = Partial<Record<"c" | "r" | "a" | "f" | "e" | "#" | "s" | "u" | "j" | "k" | "/" | "Escape", () => void>>;

/** Gmail-style single-key shortcuts. Ignored while typing, with a modifier held, or while `enabled` is false (a dialog or the composer is open). */
export function useShortcuts(map: Shortcuts, enabled: boolean) {
  const ref = useRef(map);
  ref.current = map;
  useEffect(() => {
    if (!enabled) return;
    const onKey = (e: KeyboardEvent) => {
      const t = e.target as HTMLElement | null;
      if (e.ctrlKey || e.metaKey || e.altKey || t?.closest("input, textarea, select, [contenteditable=true], [role=dialog]")) return;
      const fn = ref.current[e.key as keyof Shortcuts];
      if (!fn) return;
      e.preventDefault();
      fn();
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [enabled]);
}
