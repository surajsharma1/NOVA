"use client";
import { useState } from "react";
import { inputCls, itemCls } from "@/components/ui";
import type { WsTask } from "@/lib/workspace";
import { dueLabel, isOverdue } from "./util";

export type RowActions = {
  toggle: (t: WsTask) => void; star: (t: WsTask) => void; open: (t: WsTask) => void; rename: (t: WsTask, title: string) => void;
  move: (t: WsTask, dir: "up" | "down" | "in" | "out") => void; canMove: (t: WsTask, dir: "up" | "down" | "in" | "out") => boolean;
};
const btn = "grid h-7 w-7 shrink-0 place-items-center rounded-md text-[14px] text-muted hover:bg-white/10 hover:text-ink disabled:opacity-25 disabled:hover:bg-transparent";

export function TaskRow({ t, sub, progress, collapsed, onCollapse, selected, ordering, a }: {
  t: WsTask; sub?: boolean; progress?: [number, number]; collapsed?: boolean; onCollapse?: () => void; selected: boolean; ordering: boolean; a: RowActions;
}) {
  const [editing, setEditing] = useState(false), [text, setText] = useState(t.title);
  const save = () => { setEditing(false); if (text.trim() && text.trim() !== t.title) a.rename(t, text); else setText(t.title); };
  return (
    <div className={`${itemCls} flex-wrap !gap-2 ${sub ? "ml-6 md:ml-9" : ""} ${selected ? "!bg-accent/20" : ""}`}>
      {onCollapse ? <button className={btn} aria-label={collapsed ? "Expand subtasks" : "Collapse subtasks"} aria-expanded={!collapsed} onClick={onCollapse}>{collapsed ? "▸" : "▾"}</button> : !sub && <span className="w-7 shrink-0" />}
      <input type="checkbox" className="h-4 w-4 shrink-0" checked={t.done} aria-label={`${t.done ? "Reopen" : "Complete"} ${t.title}`} onChange={() => a.toggle(t)} />
      {editing ? (
        <input autoFocus className={`${inputCls} !h-8 min-w-0 flex-1`} value={text} aria-label="Task title" onChange={(e) => setText(e.target.value)} onBlur={save}
          onKeyDown={(e) => { if (e.key === "Enter") save(); if (e.key === "Escape") { setText(t.title); setEditing(false); } }} />
      ) : (
        <button className={`min-w-0 flex-1 truncate text-left ${t.done ? "text-muted line-through" : ""}`} onClick={() => a.open(t)} onDoubleClick={() => { setText(t.title); setEditing(true); }} title="Click for details, double-click to rename">{t.title}</button>
      )}
      {progress && progress[1] > 0 && <span className="text-[12px] text-muted" aria-label={`${progress[0]} of ${progress[1]} subtasks done`}>{progress[0]}/{progress[1]}</span>}
      {t.notes && <span className="text-[12px] text-muted" title="Has details" aria-hidden>≡</span>}
      {t.due && <span className={`text-[12px] ${isOverdue(t) ? "text-danger" : "text-muted"}`}>{dueLabel(t.due)}</span>}
      <button className={`${btn} ${t.starred ? "!text-amber-300" : ""}`} aria-pressed={t.starred} aria-label={t.starred ? `Unstar ${t.title}` : `Star ${t.title}`} onClick={() => a.star(t)}>{t.starred ? "★" : "☆"}</button>
      {ordering && !t.done && (
        <span className="flex shrink-0">
          {([["up", "↑", "Move up"], ["down", "↓", "Move down"], ["out", "⇤", "Outdent (make a task)"], ["in", "⇥", "Indent (make a subtask)"]] as const).map(([d, g, l]) => (
            <button key={d} className={btn} aria-label={`${l}: ${t.title}`} disabled={!a.canMove(t, d)} onClick={() => a.move(t, d)}>{g}</button>
          ))}
        </span>
      )}
    </div>
  );
}
