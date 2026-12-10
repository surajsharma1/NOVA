import type { WsTask } from "@/lib/workspace";

export type Sort = "mine" | "date" | "title";
export type Node = { task: WsTask; kids: WsTask[] };
export const STARRED = "starred";

export const todayKey = () => new Date().toLocaleDateString("en-CA");
export const dueLabel = (due: string) => {
  if (!due) return "";
  const key = due.slice(0, 10), t = todayKey(), tomorrow = new Date(Date.now() + 864e5).toLocaleDateString("en-CA");
  const day = key === t ? "Today" : key === tomorrow ? "Tomorrow" : new Date(`${key}T12:00:00`).toLocaleDateString([], { weekday: "short", day: "numeric", month: "short" });
  return due.length > 10 ? `${day}, ${due.slice(11, 16)}` : day;
};
export const isOverdue = (t: WsTask) => !t.done && !!t.due && t.due.slice(0, 10) < todayKey();

const byDate = (a: WsTask, b: WsTask) => (a.due || "9999").localeCompare(b.due || "9999") || a.title.localeCompare(b.title);
const byTitle = (a: WsTask, b: WsTask) => a.title.localeCompare(b.title);
const sorter = (s: Sort) => (s === "date" ? byDate : s === "title" ? byTitle : () => 0);   // Array.sort is stable: "mine" keeps the engine's order

/** Top-level tasks with their subtasks (engine order is the user's own order). */
export function buildTree(tasks: WsTask[], sort: Sort): Node[] {
  const cmp = sorter(sort), ids = new Set(tasks.map((t) => t.id));
  const kids = new Map<string, WsTask[]>();
  tasks.filter((t) => t.parent && ids.has(t.parent)).forEach((t) => kids.set(t.parent, [...(kids.get(t.parent) ?? []), t]));
  return tasks.filter((t) => !t.parent || !ids.has(t.parent)).sort(cmp).map((task) => ({ task, kids: [...(kids.get(task.id) ?? [])].sort(cmp) }));
}

export type Group = { key: string; label: string; nodes: Node[] };
/** Overdue / Today / Upcoming / No date. */
export function groupByDue(nodes: Node[]): Group[] {
  const t = todayKey(), g: Group[] = [{ key: "over", label: "Overdue", nodes: [] }, { key: "today", label: "Today", nodes: [] }, { key: "up", label: "Upcoming", nodes: [] }, { key: "none", label: "No date", nodes: [] }];
  nodes.forEach((n) => { const d = n.task.due.slice(0, 10); g[!d ? 3 : d < t ? 0 : d === t ? 1 : 2].nodes.push(n); });
  return g.filter((x) => x.nodes.length);
}

export const matches = (t: WsTask, q: string) => !q || `${t.title} ${t.notes}`.toLowerCase().includes(q.toLowerCase());

/** The api payload for moving a task one step, or null when it can't go that way. */
export function moveArgs(tasks: WsTask[], t: WsTask, dir: "up" | "down" | "in" | "out"): { parent: string; previous: string } | null {
  const sibs = tasks.filter((x) => x.parent === t.parent && !x.done), i = sibs.findIndex((x) => x.id === t.id);
  if (i < 0) return null;
  if (dir === "up") return i === 0 ? null : { parent: t.parent, previous: i >= 2 ? sibs[i - 2].id : "" };
  if (dir === "down") return i === sibs.length - 1 ? null : { parent: t.parent, previous: sibs[i + 1].id };
  if (dir === "in") {
    if (t.parent || i === 0 || tasks.some((x) => x.parent === t.id)) return null;   // Google Tasks nests one level only
    const above = sibs[i - 1], own = tasks.filter((x) => x.parent === above.id);
    return { parent: above.id, previous: own.length ? own[own.length - 1].id : "" };
  }
  return t.parent ? { parent: "", previous: t.parent } : null;
}
