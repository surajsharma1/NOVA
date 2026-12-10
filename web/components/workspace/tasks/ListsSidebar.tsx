"use client";
import { chip } from "@/components/ui";
import type { TaskList } from "@/lib/workspace";
import { STARRED } from "./util";

export function ListsSidebar({ lists, current, onPick, onNew }: { lists: TaskList[]; current: string; onPick: (id: string) => void; onNew: () => void }) {
  return (
    <nav aria-label="Task lists" className="flex gap-2 overflow-x-auto pb-1 md:w-[190px] md:shrink-0 md:flex-col md:overflow-visible md:pb-0">
      <button className={`${chip(current === STARRED)} shrink-0 text-left`} aria-pressed={current === STARRED} onClick={() => onPick(STARRED)}>★ Starred</button>
      {lists.map((l) => (
        <button key={l.id} className={`${chip(current === l.id)} shrink-0 truncate text-left`} aria-pressed={current === l.id} onClick={() => onPick(l.id)}>{l.title}</button>
      ))}
      <button className={`${chip(false)} shrink-0 text-left`} onClick={onNew}>+ New list</button>
    </nav>
  );
}
