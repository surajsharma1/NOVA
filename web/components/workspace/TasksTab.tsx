"use client";
import { useCallback, useEffect, useMemo, useState } from "react";
import { Button } from "@/components/Button";
import { Confirm } from "@/components/Confirm";
import { Empty, chip, inputCls } from "@/components/ui";
import { api } from "@/lib/bridge";
import { useNotify, useToast } from "@/lib/toast";
import type { AcctId, TaskList, WsTask } from "@/lib/workspace";
import { DetailPanel, type Patch } from "./tasks/DetailPanel";
import { ListsSidebar } from "./tasks/ListsSidebar";
import { TaskRow, type RowActions } from "./tasks/TaskRow";
import { STARRED, buildTree, groupByDue, matches, moveArgs, type Node, type Sort } from "./tasks/util";

const SORTS: [Sort, string][] = [["mine", "My order"], ["date", "Date"], ["title", "Title"]];

export function TasksTab({ provider }: { provider: AcctId }) {
  const toast = useToast(), notify = useNotify(), nest = provider === "google";
  const [lists, setLists] = useState<TaskList[] | null>(null), [cur, setCur] = useState(""), [tasks, setTasks] = useState<WsTask[] | null>(null);
  const [sort, setSort] = useState<Sort>("mine"), [q, setQ] = useState(""), [open, setOpen] = useState<string | null>(null);
  const [collapsed, setCollapsed] = useState<Set<string>>(new Set()), [showDone, setShowDone] = useState(false);
  const [title, setTitle] = useState(""), [notes, setNotes] = useState(""), [due, setDue] = useState(""), [more, setMore] = useState(false);
  const [dlg, setDlg] = useState<null | "new" | "rename" | "delList" | "delTask" | "clear">(null), [name, setName] = useState("");

  const loadLists = useCallback(() => api<TaskList[]>("tasks.lists", { provider }).then((l) => { setLists(l); setCur((c) => (c === STARRED || l.some((x) => x.id === c) ? c : l.find((x) => x.default)?.id ?? l[0]?.id ?? "")); }).catch((e) => { setLists([]); toast(e); }), [provider, toast]);
  const load = useCallback(async () => {
    if (!lists || !cur) return;
    try {
      const ids = cur === STARRED ? lists.map((l) => l.id) : [cur];
      const all = (await Promise.all(ids.map((listId) => api<WsTask[]>("tasks.list", { provider, listId, showCompleted: true })))).flat();
      setTasks(cur === STARRED ? all.filter((t) => t.starred && !t.done) : all);
    } catch (e) { setTasks([]); toast(e); }
  }, [provider, lists, cur, toast]);
  useEffect(() => { setLists(null); setTasks(null); setOpen(null); void loadLists(); }, [loadLists]);
  useEffect(() => { setTasks(null); setOpen(null); void load(); }, [load]);

  const run = async (method: string, payload: object, ok?: string) => {
    try { await api(method, { provider, ...payload }); if (ok) notify(ok); return true; } catch (e) { toast(e); return false; }
  };
  const mutate = async (method: string, payload: object, ok?: string) => { if (await run(method, payload, ok)) await load(); };
  const listId = cur === STARRED ? "" : cur;
  const add = async () => {
    if (!title.trim()) return;
    const body = { listId, title, notes, due, starred: cur === STARRED };
    if (await run("tasks.add", body)) { setTitle(""); setNotes(""); setDue(""); setMore(false); await load(); }
  };

  const a: RowActions = {
    toggle: (t) => void mutate(t.done ? "tasks.undone" : "tasks.done", { id: t.id, listId: t.listId }),
    star: (t) => void mutate("tasks.update", { id: t.id, listId: t.listId, title: t.title, starred: !t.starred }),
    open: (t) => setOpen(t.id), rename: (t, v) => void mutate("tasks.update", { id: t.id, listId: t.listId, title: v, starred: t.starred }),
    move: (t, d) => { const m = moveArgs(tasks ?? [], t, d); if (m) void mutate("tasks.move", { id: t.id, listId: t.listId, ...m }); },
    canMove: (t, d) => !!moveArgs(tasks ?? [], t, d) && (nest || false),
  };
  const ordering = nest && sort === "mine" && cur !== STARRED && !q;
  const current = tasks?.find((t) => t.id === open) ?? null;
  const save = (p: Patch) => current && void mutate("tasks.update", { id: current.id, listId: current.listId, ...p, ...(p.title !== undefined ? { starred: current.starred } : {}) }, "Task saved");

  const { active, finished, flat } = useMemo(() => {
    const list = (tasks ?? []).filter((t) => matches(t, q));
    if (q) return { active: [] as Node[], finished: [] as Node[], flat: list.map((task) => ({ task, kids: [] })) };
    const tree = buildTree(list, sort);
    return { active: tree.filter((n) => !n.task.done), finished: tree.filter((n) => n.task.done), flat: [] as Node[] };
  }, [tasks, q, sort]);

  const renderNode = (n: Node) => {
    const hidden = collapsed.has(n.task.id), done = n.kids.filter((k) => k.done).length;
    const toggle = () => setCollapsed((s) => { const x = new Set(s); if (!x.delete(n.task.id)) x.add(n.task.id); return x; });
    return (
      <div key={n.task.id} className="grid gap-1">
        <TaskRow t={n.task} a={a} ordering={ordering} selected={open === n.task.id} progress={[done, n.kids.length]} collapsed={hidden} onCollapse={n.kids.length ? toggle : undefined} />
        {!hidden && n.kids.length > 0 && <div className="grid gap-1">{n.kids.map((k) => <TaskRow key={k.id} t={k} sub a={a} ordering={ordering} selected={open === k.id} />)}</div>}
      </div>
    );
  };
  const section = (nodes: Node[]) => <ul className="grid gap-1">{nodes.map((n) => <li key={n.task.id} className="list-none">{renderNode(n)}</li>)}</ul>;

  const submitDlg = async () => {
    const kind = dlg;
    if (kind === "new" || kind === "rename") {
      if (kind === "new") { try { const l = await api<TaskList>("tasks.listCreate", { provider, title: name }); await loadLists(); setCur(l.id); } catch (e) { toast(e); return; } }
      else if (!(await run("tasks.listRename", { listId: cur, title: name }, "List renamed"))) return; else await loadLists();
    } else if (kind === "delList") { if (await run("tasks.listDelete", { listId: cur }, "List deleted")) { setCur(""); await loadLists(); } }
    else if (kind === "clear") await mutate("tasks.clearCompleted", { listId: cur }, "Completed tasks cleared");
    else if (kind === "delTask" && current) { await mutate("tasks.delete", { id: current.id, listId: current.listId }, "Task deleted"); setOpen(null); }
    setDlg(null); setName("");
  };
  const curList = lists?.find((l) => l.id === cur);
  const doneCount = (tasks ?? []).filter((t) => t.done).length;

  return (
    <div className="grid gap-4 md:grid-cols-[auto_1fr]">
      <ListsSidebar lists={lists ?? []} current={cur} onPick={setCur} onNew={() => { setName(""); setDlg("new"); }} />
      <div className="grid min-w-0 content-start gap-3">
        <div className="flex flex-wrap items-center gap-2">
          <h2 className="min-w-0 flex-1 truncate text-[20px] font-semibold">{cur === STARRED ? "Starred" : curList?.title ?? "Tasks"}</h2>
          {curList && <Button onClick={() => { setName(curList.title); setDlg("rename"); }}>Rename</Button>}
          {curList && lists && lists.length > 1 && <Button kind="danger" onClick={() => setDlg("delList")}>Delete list</Button>}
        </div>
        <form className="glass grid gap-2 rounded-card p-3" onSubmit={(e) => { e.preventDefault(); void add(); }}>
          <div className="flex gap-2">
            <input className={inputCls} value={title} onChange={(e) => setTitle(e.target.value)} placeholder="Add a task" aria-label="Add a task"
              onKeyDown={(e) => { if (e.key === "Escape") { setTitle(""); setNotes(""); setDue(""); setMore(false); } }} />
            <Button kind="primary" type="submit" disabled={!title.trim()}>Add</Button>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <button type="button" className={chip(more)} aria-pressed={more} onClick={() => setMore(!more)}>Details & date</button>
            {more && <input className={`${inputCls} !h-9 !w-auto`} type="date" value={due} onChange={(e) => setDue(e.target.value)} aria-label="Due date" />}
          </div>
          {more && <textarea className={`${inputCls} !h-20 py-2`} value={notes} onChange={(e) => setNotes(e.target.value)} placeholder="Details" aria-label="Details" />}
        </form>
        <div className="flex flex-wrap items-center gap-2">
          <input className={`${inputCls} !h-9 min-w-[140px] flex-1`} type="search" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search tasks" aria-label="Search tasks" />
          {SORTS.map(([k, l]) => <button key={k} className={chip(sort === k)} aria-pressed={sort === k} onClick={() => setSort(k)}>{l}</button>)}
        </div>
        {current && <DetailPanel task={current} canNest={nest} subtasks={(tasks ?? []).filter((t) => t.parent === current.id)} onClose={() => setOpen(null)} onSave={save}
          onDelete={() => setDlg("delTask")} onAddSub={(t) => void mutate("tasks.add", { listId: current.listId, title: t, parent: current.id })} />}
        {tasks === null ? <Empty className="!min-h-[10vh]">Loading…</Empty> : q ? (
          flat.length ? section(flat) : <Empty className="!min-h-[10vh]">No tasks match</Empty>
        ) : (
          <>
            {active.length === 0 && <Empty className="!min-h-[10vh]">{cur === STARRED ? "No starred tasks" : "All done"}</Empty>}
            {sort === "date" ? groupByDue(active).map((g) => (
              <section key={g.key} className="grid gap-1"><h3 className={`text-[13px] font-semibold ${g.key === "over" ? "text-danger" : "text-white/80"}`}>{g.label}</h3>{section(g.nodes)}</section>
            )) : section(active)}
            {cur !== STARRED && doneCount > 0 && (
              <section className="grid gap-1">
                <div className="flex items-center gap-2">
                  <button className={chip(showDone)} aria-expanded={showDone} onClick={() => setShowDone(!showDone)}>{showDone ? "▾" : "▸"} Completed ({doneCount})</button>
                  <span className="flex-1" />
                  {showDone && <Button kind="danger" onClick={() => setDlg("clear")}>Clear completed</Button>}
                </div>
                {showDone && section(finished.length ? finished : (tasks ?? []).filter((t) => t.done).map((task) => ({ task, kids: [] })))}
              </section>
            )}
          </>
        )}
      </div>
      {(dlg === "new" || dlg === "rename") && (
        <div className="fixed inset-0 z-50 grid place-items-center bg-black/50 p-4" role="dialog" aria-modal="true" aria-label={dlg === "new" ? "New list" : "Rename list"} onKeyDown={(e) => e.key === "Escape" && setDlg(null)}>
          <form className="glass grid w-full max-w-sm gap-3 rounded-card p-4" onSubmit={(e) => { e.preventDefault(); void submitDlg(); }}>
            <h3 className="text-[16px] font-semibold">{dlg === "new" ? "New list" : "Rename list"}</h3>
            <input autoFocus className={inputCls} value={name} onChange={(e) => setName(e.target.value)} placeholder="List name" aria-label="List name" />
            <div className="flex justify-end gap-2"><Button onClick={() => setDlg(null)}>Cancel</Button><Button kind="primary" type="submit" disabled={!name.trim()}>Save</Button></div>
          </form>
        </div>
      )}
      <Confirm open={dlg === "delList"} title="Delete list?" message={`${curList?.title ?? ""} and all its tasks`} onConfirm={() => void submitDlg()} onCancel={() => setDlg(null)} />
      <Confirm open={dlg === "delTask"} title="Delete task?" message={current?.title ?? ""} onConfirm={() => void submitDlg()} onCancel={() => setDlg(null)} />
      <Confirm open={dlg === "clear"} title="Clear completed?" message="Completed tasks in this list will be removed" confirmText="Clear" onConfirm={() => void submitDlg()} onCancel={() => setDlg(null)} />
    </div>
  );
}
