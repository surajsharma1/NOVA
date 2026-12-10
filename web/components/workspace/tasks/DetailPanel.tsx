"use client";
import { useEffect, useState } from "react";
import { Button } from "@/components/Button";
import { Label, areaCls, inputCls } from "@/components/ui";
import type { WsTask } from "@/lib/workspace";

export type Patch = { title?: string; notes?: string; due?: string };

export function DetailPanel({ task, subtasks, canNest, onSave, onDelete, onAddSub, onClose }: {
  task: WsTask; subtasks: WsTask[]; canNest: boolean; onSave: (p: Patch) => void; onDelete: () => void; onAddSub: (title: string) => void; onClose: () => void;
}) {
  const [f, setF] = useState({ title: task.title, notes: task.notes, date: task.due.slice(0, 10), time: task.due.slice(11, 16) });
  const [sub, setSub] = useState("");
  useEffect(() => setF({ title: task.title, notes: task.notes, date: task.due.slice(0, 10), time: task.due.slice(11, 16) }), [task]);
  const due = f.date ? (f.time && !canNest ? `${f.date}T${f.time}` : f.date) : "";
  const dirty = f.title !== task.title || f.notes !== task.notes || due !== task.due;
  const submitSub = () => { if (sub.trim()) { onAddSub(sub); setSub(""); } };
  return (
    <section className="glass grid gap-3 rounded-card p-4" aria-label="Task details" onKeyDown={(e) => e.key === "Escape" && onClose()}>
      <div className="flex items-center gap-2"><h3 className="flex-1 text-[15px] font-semibold">Details</h3><Button onClick={onClose}>Close</Button></div>
      <Label text="Title"><input className={inputCls} value={f.title} onChange={(e) => setF({ ...f, title: e.target.value })} /></Label>
      <Label text="Details"><textarea className={`${areaCls} min-h-[84px]`} value={f.notes} onChange={(e) => setF({ ...f, notes: e.target.value })} placeholder="Add details" /></Label>
      <div className="grid grid-cols-2 gap-3">
        <Label text="Due date"><input className={inputCls} type="date" value={f.date} onChange={(e) => setF({ ...f, date: e.target.value })} /></Label>
        {!canNest && <Label text="Time"><input className={inputCls} type="time" value={f.time} onChange={(e) => setF({ ...f, time: e.target.value })} /></Label>}
      </div>
      {canNest && !task.parent && (
        <div className="grid gap-2">
          <span className="text-[13px] font-semibold text-white/80">Subtasks</span>
          {subtasks.map((s) => <span key={s.id} className={`text-[13px] ${s.done ? "text-muted line-through" : ""}`}>{s.title}</span>)}
          <input className={inputCls} value={sub} onChange={(e) => setSub(e.target.value)} placeholder="Add a subtask" aria-label="Add a subtask" onKeyDown={(e) => { if (e.key === "Enter") submitSub(); }} />
        </div>
      )}
      <div className="flex justify-between gap-2">
        <Button kind="danger" onClick={onDelete}>Delete</Button>
        <Button kind="primary" disabled={!dirty || !f.title.trim()} onClick={() => onSave({ title: f.title, notes: f.notes, due })}>Save</Button>
      </div>
    </section>
  );
}
