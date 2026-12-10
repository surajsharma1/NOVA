"use client";
import { useState } from "react";
import { Button } from "@/components/Button";
import { Confirm } from "@/components/Confirm";
import { inputCls } from "@/components/ui";
import type { MailCount, MailLabel } from "@/lib/types";

type Props = {
  labels: MailLabel[]; counts: Record<string, MailCount>; folder: string; rich: boolean; narrow: boolean;
  onFolder: (id: string) => void; onCompose: () => void; onCreate: (name: string) => Promise<void>; onRename: (id: string, name: string) => Promise<void>;
  onDelete: (id: string) => Promise<void>; onSignature: () => void;
};

function Item({ l, count, active, onPick, children }: { l: MailLabel; count?: MailCount; active: boolean; onPick: () => void; children?: React.ReactNode }) {
  const n = l.id === "DRAFT" ? count?.total : count?.unread;
  return (
    <li className={`group flex items-center rounded-btn ${active ? "bg-white/[0.12]" : "hover:bg-white/[0.06]"}`}>
      <button onClick={onPick} aria-current={active ? "page" : undefined} className="flex min-w-0 flex-1 items-center gap-2 px-3 py-1.5 text-left">
        {l.color && <span aria-hidden className="h-2.5 w-2.5 shrink-0 rounded-full" style={{ background: l.color }} />}
        <span className={`min-w-0 flex-1 truncate ${n && l.id !== "DRAFT" ? "font-semibold" : ""}`}>{l.name}</span>
        {!!n && <span className="shrink-0 text-[11px] text-muted" aria-label={`${n} ${l.id === "DRAFT" ? "drafts" : "unread"}`}>{n}</span>}
      </button>
      {children}
    </li>
  );
}

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return (<><li className="px-3 pb-1 pt-3 text-[11px] uppercase tracking-wide text-muted" aria-hidden>{title}</li>{children}</>);
}

/** The left pane: compose, folders with unread counts, categories, and the user's own labels (create, rename, delete). */
export function Sidebar(p: Props) {
  const [adding, setAdding] = useState(false), [name, setName] = useState("");
  const [editing, setEditing] = useState<string | null>(null), [del, setDel] = useState<MailLabel | null>(null);
  const folders = p.labels.filter((l) => l.kind === "folder"), cats = p.labels.filter((l) => l.kind === "category"), mine = p.labels.filter((l) => l.kind === "label");

  if (p.narrow) {
    return (
      <div className="flex gap-2">
        <Button kind="primary" onClick={p.onCompose}>Write</Button>
        <select className={inputCls} value={p.folder} onChange={(e) => p.onFolder(e.target.value)} aria-label="Folder">
          {p.labels.map((l) => <option key={l.id} value={l.id}>{l.name}{p.counts[l.id]?.unread ? ` (${p.counts[l.id].unread})` : ""}</option>)}
        </select>
      </div>
    );
  }
  const submit = async () => {
    const n = name.trim();
    if (!n) return;
    if (editing) await p.onRename(editing, n); else await p.onCreate(n);
    setName(""); setAdding(false); setEditing(null);
  };
  return (
    <nav aria-label="Mail folders" className="flex min-h-0 flex-col gap-2">
      <Button kind="primary" onClick={p.onCompose} aria-label="Write a new message">Write</Button>
      <ul className="scroll-fade min-h-0 flex-1 overflow-y-auto">
        {folders.map((l) => <Item key={l.id} l={l} count={p.counts[l.id]} active={p.folder === l.id} onPick={() => p.onFolder(l.id)} />)}
        {cats.length > 0 && <Section title="Categories">{cats.map((l) => <Item key={l.id} l={l} count={p.counts[l.id]} active={p.folder === l.id} onPick={() => p.onFolder(l.id)} />)}</Section>}
        {p.rich && (
          <Section title="Labels">
            {mine.map((l) => (
              <Item key={l.id} l={l} count={p.counts[l.id]} active={p.folder === l.id} onPick={() => p.onFolder(l.id)}>
                <span className="hidden pr-1 group-focus-within:flex group-hover:flex">
                  <button className="px-1 text-muted hover:text-ink" aria-label={`Rename label ${l.name}`} onClick={() => { setEditing(l.id); setName(l.name); setAdding(true); }}>✎</button>
                  <button className="px-1 text-muted hover:text-danger" aria-label={`Delete label ${l.name}`} onClick={() => setDel(l)}>✕</button>
                </span>
              </Item>
            ))}
            <li className="px-1 pt-1">
              {adding ? (
                <form onSubmit={(e) => { e.preventDefault(); void submit(); }} className="flex gap-1">
                  <input className={`${inputCls} !h-8`} autoFocus value={name} onChange={(e) => setName(e.target.value)} placeholder="Label name" aria-label="Label name" maxLength={100}
                    onKeyDown={(e) => { if (e.key === "Escape") { setAdding(false); setEditing(null); setName(""); } }} />
                </form>
              ) : <button className="px-2 py-1 text-[12px] text-muted hover:text-ink" onClick={() => { setEditing(null); setName(""); setAdding(true); }}>+ New label</button>}
            </li>
          </Section>
        )}
      </ul>
      {p.rich && <button className="px-3 py-1 text-left text-[12px] text-muted hover:text-ink" onClick={p.onSignature}>Signature…</button>}
      <Confirm open={!!del} title="Delete label?" message={`“${del?.name ?? ""}” is removed from every message. The messages themselves stay.`}
        onConfirm={() => { const l = del; setDel(null); if (l) void p.onDelete(l.id); }} onCancel={() => setDel(null)} />
    </nav>
  );
}
