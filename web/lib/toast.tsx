"use client";
import { AnimatePresence, motion } from "framer-motion";
import { createContext, useCallback, useContext, useMemo, useRef, useState, type ReactNode } from "react";

type Item = { id: number; msg: string; tone: "error" | "info" };
type Toaster = { error: (e: unknown) => void; info: (msg: string) => void };
const Ctx = createContext<Toaster>({ error: () => {}, info: () => {} });

/** useToast() is the error reporter (call it with a caught error); useNotify() shows info messages. */
export const useToast = () => useContext(Ctx).error;
export const useNotify = () => useContext(Ctx).info;

export function ToastProvider({ children }: { children: ReactNode }) {
  const [items, setItems] = useState<Item[]>([]);
  const id = useRef(0);
  const push = useCallback((msg: string, tone: Item["tone"]) => {
    const t = { id: ++id.current, msg, tone };
    // the same message is shown once (a failing poll must not stack identical toasts)
    setItems((l) => (l.some((x) => x.msg === msg) ? l : [...l.slice(-2), t]));
    setTimeout(() => setItems((l) => l.filter((x) => x.id !== t.id)), tone === "error" ? 6000 : 3500);
  }, []);
  const api = useMemo<Toaster>(() => ({
    error: (e) => push(e instanceof Error ? e.message : String(e), "error"),
    info: (m) => push(m, "info"),
  }), [push]);
  return (
    <Ctx.Provider value={api}>
      {children}
      <div className="pointer-events-none fixed left-1/2 top-1/2 z-50 flex -translate-x-1/2 -translate-y-1/2 flex-col items-center gap-2 text-center">
        <AnimatePresence>
          {items.map((t) => (
            <motion.div key={t.id} initial={{ opacity: 0, scale: 0.96 }} animate={{ opacity: 1, scale: 1 }} exit={{ opacity: 0 }}
              transition={{ duration: 0.15 }}
              className={`glass max-w-xl rounded-btn px-4 py-2.5 text-ink ${t.tone === "error" ? "border-danger/60" : "border-ok/50"}`}>
              {t.msg}
            </motion.div>
          ))}
        </AnimatePresence>
      </div>
    </Ctx.Provider>
  );
}
