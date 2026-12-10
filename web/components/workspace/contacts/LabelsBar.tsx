"use client";
import { useState } from "react";
import { Button } from "@/components/Button";
import { chip, inputCls } from "@/components/ui";
import type { ContactLabel } from "@/lib/workspace";

/** Label filter (All / Starred / your labels) with create, rename and delete. Chips on a phone, a column on a wide screen. */
export function LabelsBar({ labels, active, total, canEdit, onPick, onCreate, onRename, onDelete }: {
  labels: ContactLabel[]; active: string; total: number; canEdit: boolean; onPick: (id: string) => void;
  onCreate: (name: string) => void; onRename: (id: string, name: string) => void; onDelete: (l: ContactLabel) => void;
}) {
  const [draft, setDraft] = useState<{ id: string; name: string } | null>(null);   // id "" = creating
  const submit = () => { if (!draft?.name.trim()) return; draft.id ? onRename(draft.id, draft.name.trim()) : onCreate(draft.name.trim()); setDraft(null); };
  const cur = labels.find((l) => l.id === active);
  return (
    <nav aria-label="Labels" className="flex flex-wrap gap-1.5 md:grid md:content-start md:gap-1">
      <button type="button" className={chip(active === "")} onClick={() => onPick("")}>All contacts · {total}</button>
      {labels.map((l) => <button key={l.id} type="button" className={chip(active === l.id)} onClick={() => onPick(l.id)}>{l.system ? "★ " : ""}{l.name} · {l.count}</button>)}
      {canEdit && !draft && <button type="button" className="cursor-pointer px-2 py-1 text-left text-[13px] text-accent hover:underline" onClick={() => setDraft({ id: "", name: "" })}>+ Create label</button>}
      {canEdit && !draft && cur && !cur.system && (
        <span className="flex gap-3 px-2 text-[12px] text-muted">
          <button type="button" className="cursor-pointer hover:text-ink" onClick={() => setDraft({ id: cur.id, name: cur.name })}>Rename</button>
          <button type="button" className="cursor-pointer hover:text-ink" onClick={() => onDelete(cur)}>Delete</button>
        </span>
      )}
      {draft && (
        <form className="flex w-full gap-1.5" onSubmit={(e) => { e.preventDefault(); submit(); }}>
          <input autoFocus aria-label="Label name" className={inputCls} value={draft.name} maxLength={100} placeholder="Label name" onChange={(e) => setDraft({ ...draft, name: e.target.value })} onKeyDown={(e) => e.key === "Escape" && setDraft(null)} />
          <Button type="submit" kind="primary" className="!px-3">OK</Button>
        </form>
      )}
    </nav>
  );
}
