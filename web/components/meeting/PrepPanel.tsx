"use client";
import { useCallback, useEffect, useState } from "react";
import { api } from "@/lib/bridge";
import { useToast } from "@/lib/toast";
import type { MeetingPrep } from "@/lib/types";
import { Button } from "../Button";
import { Empty, Label, areaCls } from "../ui";
import { NotePicker } from "./NotePicker";

/** Agenda, context and the notes you chose to keep at hand - editable while the meeting runs. */
export function PrepPanel({ sessionId }: { sessionId: number }) {
  const toast = useToast();
  const [prep, setPrep] = useState<MeetingPrep | null>(null);
  const [open, setOpen] = useState<number | null>(null);
  const [picking, setPicking] = useState(false);
  const [agenda, setAgenda] = useState(""), [context, setContext] = useState("");

  const load = useCallback(() => api<MeetingPrep>("meeting.prep", { id: sessionId }).then((p) => { setPrep(p); setAgenda(p.agenda); setContext(p.context); }).catch(toast), [sessionId, toast]);
  useEffect(() => { void load(); }, [load]);
  if (!prep) return <Empty>Loading…</Empty>;

  const saveText = () => api("meeting.setPrep", { id: sessionId, agenda, context }).catch(toast);
  const toggle = async (id: number, on: boolean) => {
    try { setPrep(await api<MeetingPrep>("meeting.setPrep", { id: sessionId, attach: on ? [id] : [], detach: on ? [] : [id] })); } catch (e) { toast(e); }
  };

  return (
    <div className="grid gap-3">
      <Label text="Agenda"><textarea className={areaCls} rows={4} value={agenda} onChange={(e) => setAgenda(e.target.value)} onBlur={saveText} placeholder="Nothing yet — add an agenda any time" /></Label>
      <Label text="Context (also given to the AI)"><textarea className={areaCls} rows={3} value={context} onChange={(e) => setContext(e.target.value)} onBlur={saveText} /></Label>
      <div className="flex items-center gap-2"><h3 className="flex-1 font-semibold">Notes at hand ({prep.notes.length})</h3>
        <Button className="!h-8 !px-3" onClick={() => setPicking(!picking)}>{picking ? "Done" : "Choose notes"}</Button></div>
      {picking && <NotePicker selected={new Set(prep.notes.map((n) => n.id))} onToggle={toggle} />}
      {prep.notes.length === 0 && !picking && <p className="text-[13px] text-muted">No notes attached. Use “Choose notes” to keep prepared notes visible here.</p>}
      {prep.notes.map((n) => (
        <div key={n.id} className="rounded-btn border border-line/70 bg-raised/40">
          <button className="flex w-full cursor-pointer items-center gap-2 px-3 py-2 text-left font-medium" onClick={() => setOpen(open === n.id ? null : n.id)}>
            <span className="flex-1 truncate">{n.title || "Untitled"}</span><span className="text-muted">{open === n.id ? "–" : "+"}</span></button>
          {open === n.id && <pre className="max-h-72 overflow-y-auto whitespace-pre-wrap px-3 pb-3 font-sans text-[14px] leading-relaxed">{n.body || "(empty)"}</pre>}
        </div>
      ))}
    </div>
  );
}
