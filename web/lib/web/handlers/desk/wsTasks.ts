// Tasks (web demo): several lists, notes, due dates, subtasks, star, reorder, completed. Mirrors core/ws_tasks.py.
import type { TaskList, WsTask } from "@/lib/workspace";
import { fail, get, put, uid, type Handlers } from "../../store";

const DAY = 864e5;
const LISTS = "desk.tasks2.lists", ITEMS = "desk.tasks2.items";
const pad = (n: number) => String(n).padStart(2, "0");
const dueIn = (n: number) => { const d = new Date(Date.now() + n * DAY); return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`; };
const T = (id: string, listId: string, title: string, due: string, o: Partial<WsTask> = {}): WsTask => ({ id, listId, title, due, notes: "", parent: "", position: "", starred: false, done: false, completed: "", ...o });

const seedLists = (): TaskList[] => [{ id: "L-my", title: "My Tasks", default: true }, { id: "L-work", title: "Work", default: false }, { id: "L-home", title: "Home", default: false }];
const seedItems = (): WsTask[] => [
  T("tk4", "L-my", "Reply to Lumen Labs security questionnaire", dueIn(1), { starred: true, notes: "Section 4 needs the encryption details." }),
  T("tk1", "L-my", "Record the 90 second hackathon walkthrough", dueIn(2)),
  T("tk1a", "L-my", "Write the script", dueIn(1), { parent: "tk1", done: true, completed: dueIn(-1) }),
  T("tk1b", "L-my", "Capture screen footage", dueIn(2), { parent: "tk1" }),
  T("tk2", "L-my", "Write README section: how NOVA stays local-first", dueIn(3)),
  T("tk7", "L-my", "Review Arjun's FastAPI pull request", dueIn(-2), { starred: true }),
  T("tk6", "L-my", "Book dentist follow-up", ""),
  T("tk9", "L-my", "Send the invoice to Pixelhaus", dueIn(-5), { done: true, completed: dueIn(-4) }),
  T("tk3", "L-work", "Fix mic permission prompt on Wayland", dueIn(0), { notes: "Portal request fails on GNOME 46." }),
  T("tk8", "L-work", "Pick a name for the plugin API", ""),
  T("tk5", "L-home", "Renew domain nova-assistant.dev", dueIn(12)),
  T("tk10", "L-home", "Buy a desk lamp", ""),
];

const lists = () => get<TaskList[]>(LISTS, seedLists);
const items = () => get<WsTask[]>(ITEMS, seedItems);
const defaultId = () => lists().find((l) => l.default)?.id ?? lists()[0].id;
const lid = (p: { listId?: string }) => { const id = p.listId || defaultId(); if (!lists().some((l) => l.id === id)) throw fail("That list doesn't exist."); return id; };
const need = (s: unknown, what = "title") => { const t = String(s ?? "").split(/\s+/).filter(Boolean).join(" "); if (!t || t.length > 300) throw fail(`Give it a ${what} (up to 300 characters).`); return t; };
const checkDue = (d: unknown) => { const s = String(d ?? "").trim(); if (s && !/^\d{4}-\d{2}-\d{2}$/.test(s)) throw fail("That due date isn't valid."); return s; };
const must = (all: WsTask[], id: string, listId: string) => { const t = all.find((x) => x.id === id && x.listId === listId); if (!t) throw fail("That task isn't valid."); return t; };
const patch = (id: string, listId: string, f: (t: WsTask) => Partial<WsTask>) => { const all = items(); must(all, id, listId); put(ITEMS, all.map((t) => (t.id === id ? { ...t, ...f(t) } : t))); return {}; };
const subtree = (all: WsTask[], id: string): Set<string> => {
  const ids = new Set([id]);
  for (let grew = true; grew;) { grew = false; all.forEach((t) => { if (t.parent && ids.has(t.parent) && !ids.has(t.id)) { ids.add(t.id); grew = true; } }); }
  return ids;
};

export const handlers: Handlers = {
  "tasks.lists": (p: { provider?: string }) => (p.provider === "microsoft" ? [] : lists()),
  "tasks.listCreate": (p: { title: string }) => { const l: TaskList = { id: `L-${uid()}`, title: need(p.title, "name"), default: false }; put(LISTS, [...lists(), l]); return l; },
  "tasks.listRename": (p: { listId: string; title: string }) => { const title = need(p.title, "name"); lid(p); put(LISTS, lists().map((l) => (l.id === p.listId ? { ...l, title } : l))); return {}; },
  "tasks.listDelete": (p: { listId: string }) => {
    const id = lid(p);
    if (lists().length < 2) throw fail("You need at least one list.");
    const rest = lists().filter((l) => l.id !== id);
    put(LISTS, rest.some((l) => l.default) ? rest : rest.map((l, i) => ({ ...l, default: i === 0 })));
    put(ITEMS, items().filter((t) => t.listId !== id));
    return {};
  },
  "tasks.list": (p: { provider?: string; listId?: string; showCompleted?: boolean }) => (p.provider === "microsoft" ? [] : items().filter((t) => t.listId === lid(p) && (p.showCompleted || !t.done))),
  "tasks.add": (p: { listId?: string; title: string; notes?: string; due?: string; parent?: string; previous?: string; starred?: boolean }) => {
    const listId = lid(p), all = items();
    const t = T(`tk-${uid()}`, listId, need(p.title), checkDue(p.due), { notes: String(p.notes ?? "").trim().slice(0, 8000), parent: p.parent ?? "", starred: !!p.starred });
    if (t.parent) must(all, t.parent, listId);
    const after = p.previous ? all.findIndex((x) => x.id === p.previous && x.listId === listId) : -1;
    const at = after >= 0 ? after + subtree(all, all[after].id).size : t.parent ? all.findIndex((x) => x.id === t.parent) + 1 : -1;
    put(ITEMS, at >= 0 ? [...all.slice(0, at), t, ...all.slice(at)] : [...all, t]);
    return t;
  },
  "tasks.update": (p: { id: string; listId?: string; title?: string; notes?: string; due?: string; starred?: boolean }) => {
    const listId = lid(p), next: Partial<WsTask> = {};
    if (p.title !== undefined) next.title = need(p.title);
    if (p.notes !== undefined) next.notes = String(p.notes).trim().slice(0, 8000);
    if (p.due !== undefined) next.due = checkDue(p.due);
    if (p.starred !== undefined) next.starred = !!p.starred;
    if (!Object.keys(next).length) throw fail("Nothing to change.");
    return patch(p.id, listId, () => next);
  },
  "tasks.done": (p: { id: string; listId?: string }) => patch(p.id, lid(p), () => ({ done: true, completed: dueIn(0) })),
  "tasks.undone": (p: { id: string; listId?: string }) => patch(p.id, lid(p), () => ({ done: false, completed: "" })),
  "tasks.delete": (p: { id: string; listId?: string }) => { const listId = lid(p), all = items(); must(all, p.id, listId); const gone = subtree(all, p.id); put(ITEMS, all.filter((t) => !gone.has(t.id))); return {}; },
  "tasks.move": (p: { id: string; listId?: string; parent?: string; previous?: string }) => {
    const listId = lid(p), all = items(), t = must(all, p.id, listId), gone = subtree(all, p.id);
    if (p.parent && (gone.has(p.parent) || !all.some((x) => x.id === p.parent && x.listId === listId))) throw fail("That task can't go there.");
    const moving = all.filter((x) => gone.has(x.id)).map((x) => (x.id === t.id ? { ...x, parent: p.parent ?? "" } : x)), rest = all.filter((x) => !gone.has(x.id));
    const prev = p.previous ? rest.findIndex((x) => x.id === p.previous) : -1;
    const at = prev >= 0 ? prev + subtree(rest, rest[prev].id).size : p.parent ? rest.findIndex((x) => x.id === p.parent) + 1 : rest.findIndex((x) => x.listId === listId);
    const i = Math.max(at, 0);
    put(ITEMS, [...rest.slice(0, i), ...moving, ...rest.slice(i)]);
    return {};
  },
  "tasks.clearCompleted": (p: { listId?: string }) => { const listId = lid(p); put(ITEMS, items().filter((t) => !(t.listId === listId && t.done))); return {}; },
};
