"use client";
import { useEffect, useState } from "react";
import { api } from "@/lib/bridge";
import { useToast } from "@/lib/toast";
import type { NoteItem } from "@/lib/types";
import { inputCls } from "../ui";

/** Choose which of your existing notes to keep at hand for this meeting. */
export function NotePicker({ selected, onToggle }: { selected: Set<number>; onToggle: (id: number, on: boolean) => void }) {
  const toast = useToast();
  const [notes, setNotes] = useState<NoteItem[]>([]);
  const [q, setQ] = useState("");
  useEffect(() => { api<NoteItem[]>("notes.list", { query: q }).then(setNotes).catch(toast); }, [q, toast]);
  return (
    <div className="grid gap-2">
      <input className={`${inputCls} !h-9`} placeholder="Search your notes…" value={q} onChange={(e) => setQ(e.target.value)} />
      <div className="max-h-44 overflow-y-auto rounded-btn border border-line/70">
        {notes.length === 0 && <p className="p-3 text-[13px] text-muted">No notes found.</p>}
        {notes.map((n) => (
          <label key={n.id} className="flex cursor-pointer items-start gap-2 px-3 py-1.5 transition-colors duration-150 hover:bg-raised/50">
            <input type="checkbox" className="mt-1" checked={selected.has(n.id)} onChange={(e) => onToggle(n.id, e.target.checked)} />
            <span className="min-w-0 flex-1"><span className="font-medium">{n.title || "Untitled"}</span>
              <span className="block truncate text-[12px] text-muted">{n.preview}</span></span>
          </label>
        ))}
      </div>
    </div>
  );
}
