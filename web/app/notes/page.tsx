"use client";
import { AnimatePresence, motion } from "framer-motion";
import { useCallback, useEffect, useRef, useState } from "react";
import { Button } from "@/components/Button";
import { Confirm } from "@/components/Confirm";
import { Markdown } from "@/components/Markdown";
import { Toolbar } from "@/components/NoteTools";
import { format, toggleTask, type Kind } from "@/lib/noteFormat";
import { DEFAULT_STYLE, styleVars, WIDTHS, type NoteStyle } from "@/lib/noteStyle";
import { api } from "@/lib/bridge";
import type { Note, NoteItem } from "@/lib/types";
import { useShortcut } from "@/lib/shortcuts";
import { useToast } from "@/lib/toast";
import { Empty } from "@/components/ui";

const fmt = (iso: string) => new Date(iso).toLocaleString([], { month: "short", day: "2-digit", hour: "2-digit", minute: "2-digit" });

export default function NotesPage() {
  const toast = useToast();
  const [items, setItems] = useState<NoteItem[]>([]);
  const [query, setQuery] = useState("");
  const [cur, setCur] = useState<Note | null>(null);
  const [confirm, setConfirm] = useState(false);
  const draft = useRef<Note | null>(null);
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const queryRef = useRef("");
  const searchRef = useRef<HTMLInputElement>(null);
  const areaRef = useRef<HTMLTextAreaElement>(null);
  const [style, setStyleState] = useState<NoteStyle>(DEFAULT_STYLE);
  const styleRef = useRef(DEFAULT_STYLE);
  const styleTimer = useRef<ReturnType<typeof setTimeout> | null>(null);

  useEffect(() => { api<NoteStyle>("notes.style").then((v) => { styleRef.current = v; setStyleState(v); }).catch(() => {}); }, []);
  const changeStyle = (patch: Partial<NoteStyle>) => {
    const next = { ...styleRef.current, ...patch };
    styleRef.current = next;
    setStyleState(next);
    if (styleTimer.current) clearTimeout(styleTimer.current);
    styleTimer.current = setTimeout(() => { api("notes.setStyle", next).catch(toast); }, 300);
  };

  const refresh = useCallback(async () => {
    try { setItems(await api<NoteItem[]>("notes.list", { query: queryRef.current })); } catch (e) { toast(e); }
  }, [toast]);

  const save = useCallback(async () => {
    if (timer.current) clearTimeout(timer.current);
    timer.current = null;
    const d = draft.current;
    if (!d) return;
    try { await api("notes.update", { id: d.id, title: d.title, body: d.body }); await refresh(); } catch (e) { toast(e); }
  }, [refresh, toast]);

  const select = useCallback(async (id: number) => {
    if (timer.current) await save();
    try {
      const n = await api<Note>("notes.get", { id });
      draft.current = n;
      setCur(n);
    } catch (e) { toast(e); }
  }, [save, toast]);

  const edit = (patch: Partial<Note>) => {
    if (!cur) return;
    const n = { ...cur, ...patch };
    draft.current = n;
    setCur(n);
    if (timer.current) clearTimeout(timer.current);
    timer.current = setTimeout(save, 500); // autosave after 500 ms idle
  };

  const create = async () => {
    try {
      if (timer.current) await save();
      const { id } = await api<{ id: number }>("notes.create");
      await refresh();
      await select(id);
    } catch (e) { toast(e); }
  };

  const togglePin = async () => {
    if (!cur) return;
    try {
      if (timer.current) await save();
      await api("notes.setPinned", { id: cur.id, pinned: !cur.pinned });
      const n = { ...cur, pinned: !cur.pinned };
      draft.current = n;
      setCur(n);
      await refresh();
    } catch (e) { toast(e); }
  };

  const remove = async () => {
    if (!cur) return;
    setConfirm(false);
    try {
      if (timer.current) clearTimeout(timer.current);
      timer.current = null;
      await api("notes.delete", { id: cur.id });
      draft.current = null;
      setCur(null);
      await refresh();
    } catch (e) { toast(e); }
  };

  useEffect(() => {
    const id = Number(new URLSearchParams(location.search).get("id"));
    refresh().then(() => { if (id) void select(id); });
    return () => { if (timer.current) { const d = draft.current; clearTimeout(timer.current); if (d) void api("notes.update", { id: d.id, title: d.title, body: d.body }); } };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const apply = (kind: Kind) => {
    const ta = areaRef.current;
    if (!cur || !ta) return;
    const r = format(cur.body, ta.selectionStart, ta.selectionEnd, kind);
    edit({ body: r.body });
    requestAnimationFrame(() => { ta.focus(); ta.setSelectionRange(r.start, r.end); });
  };
  const writing = style.view !== "preview";

  useShortcut("ctrl+b", () => apply("bold"), !!cur && writing);
  useShortcut("ctrl+i", () => apply("italic"), !!cur && writing);
  useShortcut("ctrl+n", () => void create());
  useShortcut("ctrl+f", () => searchRef.current?.focus());
  useShortcut("ctrl+s", () => void save());
  useShortcut("delete", () => setConfirm(true), !!cur && !confirm);

  return (
    <div className="flex h-full min-h-0 gap-4 px-[var(--gutter)] pb-5 pt-1">
      <section className="flex min-h-0 w-[320px] shrink-0 flex-col gap-3">
        <h1 className="sr-only">Notes</h1>
        <input ref={searchRef} value={query} placeholder="Search notes…" onChange={(e) => { setQuery(e.target.value); queryRef.current = e.target.value; refresh(); }}
          className="glass h-10 rounded-btn px-3 text-ink placeholder:text-muted focus:border-accent" />
        <Button kind="primary" onClick={create}>New note</Button>
        <div className="-mr-1 flex flex-1 flex-col gap-1 overflow-y-auto pr-1">
          <AnimatePresence initial={false}>
            {items.map((n) => (
              <motion.button layout key={n.id} onClick={() => select(n.id)} initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }}
                transition={{ duration: 0.15 }}
                className={`h-[76px] shrink-0 cursor-pointer rounded-btn border px-3 py-2 text-left transition-colors duration-150 ${cur?.id === n.id ? "border-line bg-raised/80" : "border-transparent hover:bg-surface/70"}`}>
                <div className="flex items-center gap-2">
                  <span className={`flex-1 truncate text-[15px] font-semibold ${n.title ? "" : "text-muted"}`}>{n.title || "Untitled"}</span>
                  {n.pinned && <span className="text-[10px] font-bold text-accent">PIN</span>}
                </div>
                <div className="truncate text-[12px] text-muted">{n.preview || "No content"}</div>
                <div className="text-[11px] text-muted/70">{fmt(n.updatedAt)}</div>
              </motion.button>
            ))}
          </AnimatePresence>
          {items.length === 0 && <Empty className="!min-h-[30vh]" title="No notes yet">Create a note to get started.</Empty>}
        </div>
      </section>

      <section className="glass relative flex-1 rounded-card p-5">
        {!cur ? (
          <div className="grid h-full place-items-center text-[15px] text-muted">Select a note or create a new one</div>
        ) : (
          <motion.div key={cur.id} initial={{ opacity: 0 }} animate={{ opacity: 1 }} transition={{ duration: 0.2 }} className="flex h-full flex-col gap-3">
            <div className="flex items-center gap-2">
              <input value={cur.title} placeholder="Title" onChange={(e) => edit({ title: e.target.value })}
                className="flex-1 bg-transparent text-[22px] font-bold placeholder:text-muted" />
              <Button onClick={togglePin}>{cur.pinned ? "Unpin" : "Pin"}</Button>
              <Button kind="danger" onClick={() => setConfirm(true)}>Delete</Button>
            </div>
            <Toolbar onFormat={(k) => { if (!writing) changeStyle({ view: "split" }); setTimeout(() => apply(k), 0); }} style={style} onStyle={changeStyle} />
            <div className="h-px bg-line" />
            <div className="flex min-h-0 flex-1 gap-4" style={styleVars(style)}>
              {writing && (
                <textarea ref={areaRef} value={cur.body} placeholder="Start typing — saved automatically. Use the toolbar above to format."
                  onChange={(e) => edit({ body: e.target.value })}
                  style={{ fontFamily: "var(--n-font)", fontSize: "var(--n-size)", lineHeight: "var(--n-lh)", textAlign: "var(--n-align)" as "left",
                    maxWidth: style.view === "edit" ? WIDTHS[style.width] : undefined }}
                  className={`resize-none bg-transparent placeholder:text-muted ${style.view === "split" ? "w-1/2 border-r border-line pr-4" : "mx-auto w-full"}`}
 />
              )}
              {style.view !== "edit" && (
                <div className={`min-h-0 overflow-y-auto pr-1 ${style.view === "split" ? "w-1/2" : "w-full"}`}>
                  <div className="mx-auto" style={{ maxWidth: style.view === "split" ? "100%" : WIDTHS[style.width] }}>
                    {cur.body.trim() ? <Markdown text={cur.body} onToggleTask={(line, done) => edit({ body: toggleTask(cur.body, line, done) })} />
                      : <p className="text-muted">Nothing here yet.</p>}
                  </div>
                </div>
              )}
            </div>
          </motion.div>
        )}
      </section>

      <Confirm open={confirm} title="Delete this note?" message="This permanently removes the note from NOVA."
        onConfirm={remove} onCancel={() => setConfirm(false)} />
    </div>
  );
}
