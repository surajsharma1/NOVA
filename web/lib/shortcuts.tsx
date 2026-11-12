"use client";
import { createContext, useContext, useEffect, useRef, type ReactNode } from "react";

type Handler = (e: KeyboardEvent) => void;
type Registry = { register: (combo: string, fn: Handler) => () => void };
const Ctx = createContext<Registry>({ register: () => () => {} });

export const isTyping = (t: EventTarget | null) => {
  const el = t as HTMLElement | null;
  return !!el && (el.tagName === "INPUT" || el.tagName === "TEXTAREA" || el.tagName === "SELECT" || el.isContentEditable);
};

/** "ctrl+n", "delete", "ctrl+shift+k", "?" ... (ctrl also matches the meta key) */
export function comboOf(e: KeyboardEvent) {
  const key = e.key.length === 1 ? e.key.toLowerCase() : e.key.toLowerCase();
  const parts = [];
  if (e.ctrlKey || e.metaKey) parts.push("ctrl");
  if (e.altKey) parts.push("alt");
  if (e.shiftKey && !(key.length === 1 && !/[a-z]/.test(key))) parts.push("shift");
  return [...parts, key].join("+");
}

export function ShortcutProvider({ children }: { children: ReactNode }) {
  const map = useRef(new Map<string, Handler[]>());
  const api = useRef<Registry>({
    register(combo, fn) {
      const list = map.current.get(combo) ?? [];
      map.current.set(combo, [...list, fn]);
      return () => map.current.set(combo, (map.current.get(combo) ?? []).filter((f) => f !== fn));
    },
  });
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const combo = comboOf(e);
      const list = map.current.get(combo);
      if (!list?.length) return;
      // bare keys (Delete, ?, ...) must never hijack text editing; ctrl combos and Escape may
      if (isTyping(e.target) && !combo.startsWith("ctrl") && combo !== "escape") return;
      e.preventDefault();
      list[list.length - 1](e); // most recently mounted handler wins
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);
  return <Ctx.Provider value={api.current}>{children}</Ctx.Provider>;
}

export function useShortcut(combo: string, fn: Handler, enabled = true) {
  const { register } = useContext(Ctx);
  const saved = useRef(fn);
  saved.current = fn;
  useEffect(() => (enabled ? register(combo, (e) => saved.current(e)) : undefined), [combo, enabled, register]);
}

export const HELP: [string, string][] = [
  ["Ctrl+K", "Command palette"], ["?", "This help"], ["Ctrl+1 … 9", "Go to Home / Notes / Projects / Docker / Workflows / Meeting / Music / Storage / Assistant (Settings: Ctrl+K)"],
  ["Ctrl+N", "New note / project / workflow (on that page)"], ["Ctrl+F", "Search notes"], ["Ctrl+S", "Save (workflows)"],
  ["Ctrl+Enter", "Save & run workflow"], ["Delete", "Delete the selected item (asks to confirm)"], ["Esc", "Close dialog or palette"],
];
