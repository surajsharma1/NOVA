"use client";
import { AnimatePresence, motion } from "framer-motion";
import { useRouter } from "next/navigation";
import { useEffect, useMemo, useState } from "react";
import { api } from "@/lib/bridge";
import { HELP, useShortcut } from "@/lib/shortcuts";
import { useNotify, useToast } from "@/lib/toast";
import { APPS as NAV } from "./Dock";

// Global keyboard layer: page switching, command palette (Ctrl+K) and help (?).
export function Palette() {
  const router = useRouter();
  const toast = useToast(), notify = useNotify();
  const [mode, setMode] = useState<null | "palette" | "help">(null);
  const [q, setQ] = useState("");
  const [idx, setIdx] = useState(0);

  NAV.forEach((n, i) => {
    // eslint-disable-next-line react-hooks/rules-of-hooks
    useShortcut(`ctrl+${i + 1}`, () => router.push(n.href));
  });
  useShortcut("ctrl+k", () => { setQ(""); setIdx(0); setMode((m) => (m === "palette" ? null : "palette")); });
  useShortcut("?", () => setMode((m) => (m === "help" ? null : "help")));
  useShortcut("escape", () => setMode(null), mode !== null);

  const commands = useMemo(() => [
    ...NAV.map((n) => ({ label: `Go to ${n.label}`, run: () => router.push(n.href) })),
    { label: "New note", run: async () => { const { id } = await api<{ id: number }>("notes.create"); router.push(`/notes/?id=${id}`); } },
    { label: "Export all notes to Markdown", run: async () => { const r = await api<{ path: string }>("export.notes"); notify(`Exported to ${r.path}`); } },
    { label: "Keyboard shortcuts", run: () => setMode("help") },
  ], [router, notify]);
  const shown = commands.filter((c) => c.label.toLowerCase().includes(q.toLowerCase()));
  useEffect(() => { setIdx(0); }, [q]);

  const go = async (i: number) => {
    const c = shown[i];
    if (!c) return;
    setMode((m) => (m === "palette" ? null : m));
    try { await c.run(); } catch (e) { toast(e); }
  };

  return (
    <AnimatePresence>
      {mode && (
        <motion.div className="fixed inset-0 z-40 grid place-items-start justify-center bg-black/60 pt-[14vh]" onClick={() => setMode(null)}
          initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} transition={{ duration: 0.15 }}>
          <motion.div className="glass w-[480px] rounded-card p-4" onClick={(e) => e.stopPropagation()}
            initial={{ y: -8 }} animate={{ y: 0 }} transition={{ duration: 0.15 }}>
            {mode === "help" ? (
              <>
                <h2 className="mb-3 text-[16px] font-semibold">Keyboard shortcuts</h2>
                <div className="grid gap-1.5">
                  {HELP.map(([k, d]) => (
                    <div key={k} className="flex items-center gap-3"><kbd className="min-w-24 rounded bg-raised px-2 py-0.5 font-mono text-[12px]">{k}</kbd><span className="text-muted">{d}</span></div>
                  ))}
                </div>
                <p className="mt-3 text-[12px] text-muted">Quick note from any app: bind a KDE shortcut to <code>start.sh --quick-note</code> (see Settings).</p>
              </>
            ) : (
              <>
                <input autoFocus value={q} placeholder="Type a command…" onChange={(e) => setQ(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === "ArrowDown") { e.preventDefault(); setIdx((i) => Math.min(i + 1, shown.length - 1)); }
                    if (e.key === "ArrowUp") { e.preventDefault(); setIdx((i) => Math.max(i - 1, 0)); }
                    if (e.key === "Enter") void go(idx);
                  }}
                  className="h-10 w-full rounded-btn border border-line bg-bg/60 px-3 text-ink placeholder:text-muted focus:border-accent" />
                <div className="mt-2 grid gap-0.5">
                  {shown.map((c, i) => (
                    <button key={c.label} onClick={() => go(i)} onMouseEnter={() => setIdx(i)}
                      className={`cursor-pointer rounded-btn px-3 py-2 text-left ${i === idx ? "bg-accent/20" : ""}`}>{c.label}</button>
                  ))}
                  {shown.length === 0 && <p className="px-3 py-2 text-muted">No matching command</p>}
                </div>
              </>
            )}
          </motion.div>
        </motion.div>
      )}
    </AnimatePresence>
  );
}
