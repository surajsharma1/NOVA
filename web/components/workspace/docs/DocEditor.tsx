"use client";
import { useCallback, useEffect, useState } from "react";
import { Button } from "@/components/Button";
import { Empty, areaCls, inputCls } from "@/components/ui";
import { api } from "@/lib/bridge";
import { useNotify, useToast } from "@/lib/toast";
import type { FileRow } from "@/lib/workspace";
import { DocView } from "./DocView";
import type { DocData } from "./types";

export function DocEditor({ file, onRenamed }: { file: FileRow; onRenamed: (name: string) => void }) {
  const toast = useToast(), notify = useNotify();
  const [doc, setDoc] = useState<DocData | null>(null), [text, setText] = useState(""), [level, setLevel] = useState(1), [find, setFind] = useState(""), [repl, setRepl] = useState("");
  const [name, setName] = useState(file.name), [busy, setBusy] = useState("");
  const load = useCallback(() => api<DocData>("docs.read", { id: file.id }).then(setDoc).catch((e) => { setDoc({ title: "", text: "", blocks: [], words: 0 }); toast(e); }), [file.id, toast]);
  useEffect(() => { setDoc(null); setName(file.name); void load(); }, [file.id, file.name, load]);

  const edit = async (action: string, extra: object, done: (r: { changed?: number }) => string) => {
    setBusy(action);
    try { const r = await api<{ changed?: number }>("docs.edit", { id: file.id, action, ...extra }); notify(done(r)); await load(); return true; } catch (e) { toast(e); return false; } finally { setBusy(""); }
  };
  const rename = async () => {
    const n = name.trim();
    if (!n || n === file.name) return;
    try { await api("files.rename", { provider: "google", id: file.id, name: n }); onRenamed(n); notify("Renamed"); } catch (e) { toast(e); setName(file.name); }
  };
  const exportAs = async (format: string) => {
    setBusy("export");
    try { const { path } = await api<{ path: string }>("files.export", { provider: "google", id: file.id, format }); notify(`Saved to ${path}`); } catch (e) { toast(e); } finally { setBusy(""); }
  };

  return (
    <div className="grid gap-3">
      <div className="flex flex-wrap items-center gap-2">
        <input className={`${inputCls} min-w-[180px] flex-1 !font-semibold`} value={name} onChange={(e) => setName(e.target.value)} onBlur={() => void rename()} onKeyDown={(e) => e.key === "Enter" && e.currentTarget.blur()} aria-label="Document name" />
        <span className="text-[12px] text-muted" aria-live="polite">{doc ? `${doc.words.toLocaleString()} words` : ""}</span>
        {(["pdf", "docx", "txt"] as const).map((f) => <Button key={f} disabled={busy === "export"} onClick={() => void exportAs(f)}>{f.toUpperCase()}</Button>)}
        {file.link && <Button onClick={() => void api("files.open", { url: file.link }).catch(toast)}>Open in browser</Button>}
      </div>
      <div className="glass max-h-[46vh] overflow-y-auto rounded-card p-5">{doc === null ? <Empty>Loading…</Empty> : <DocView blocks={doc.blocks} />}</div>
      <div className="grid gap-2">
        <textarea className={areaCls} rows={3} value={text} onChange={(e) => setText(e.target.value)} placeholder="Write something to add at the end of the document" aria-label="Text to add" />
        <div className="flex flex-wrap items-center justify-end gap-2">
          <select className={`${inputCls} !w-auto`} value={level} onChange={(e) => setLevel(Number(e.target.value))} aria-label="Heading level">{[1, 2, 3, 4, 5, 6].map((n) => <option key={n} value={n}>Heading {n}</option>)}</select>
          <Button disabled={!text.trim() || !!busy} onClick={() => void edit("heading", { text, level }, () => "Heading added").then((ok) => ok && setText(""))}>Insert heading</Button>
          <Button kind="primary" disabled={!text.trim() || !!busy} onClick={() => void edit("paragraph", { text }, () => "Paragraph added").then((ok) => ok && setText(""))}>Insert paragraph</Button>
        </div>
      </div>
      <form className="flex flex-wrap items-center gap-2" onSubmit={(e) => { e.preventDefault(); if (find) void edit("replace", { find, replace: repl }, (r) => `Replaced ${r.changed ?? 0} match${r.changed === 1 ? "" : "es"}`); }}>
        <input className={`${inputCls} min-w-[120px] flex-1`} value={find} onChange={(e) => setFind(e.target.value)} placeholder="Find" aria-label="Find text" />
        <input className={`${inputCls} min-w-[120px] flex-1`} value={repl} onChange={(e) => setRepl(e.target.value)} placeholder="Replace with" aria-label="Replace with" />
        <Button type="submit" disabled={!find || !!busy}>Replace all</Button>
      </form>
    </div>
  );
}
