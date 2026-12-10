"use client";
import { useCallback, useEffect, useState } from "react";
import { Button } from "@/components/Button";
import { Confirm } from "@/components/Confirm";
import { PathField } from "@/components/FolderPicker";
import { TiltCard } from "@/components/TiltCard";
import { Empty, Label, Page, Tag, areaCls, inputCls } from "@/components/ui";
import { api } from "@/lib/bridge";
import { useShortcut } from "@/lib/shortcuts";
import { useNotify, useToast } from "@/lib/toast";
import type { Project, StartResult } from "@/lib/types";

type Draft = { id?: number; name: string; folder: string; editorCmd: string; terminals: string; ports: string; pinned: boolean };
const blank: Draft = { name: "", folder: "", editorCmd: "", terminals: "", ports: "", pinned: false };

const toDraft = (p: Project): Draft => ({
  id: p.id, name: p.name, folder: p.folder, editorCmd: p.editorCmd,
  terminals: p.terminalCmds.join("\n"), ports: p.ports.join(", "), pinned: p.pinned,
});

export default function ProjectsPage() {
  const toast = useToast(), notify = useNotify();
  const [projects, setProjects] = useState<Project[]>([]);
  const [draft, setDraft] = useState<Draft | null>(null);
  const [del, setDel] = useState<Project | null>(null);
  const [busy, setBusy] = useState<number | null>(null);
  const [sel, setSel] = useState<number | null>(null);

  const load = useCallback(() => api<Project[]>("projects.list").then(setProjects).catch(toast), [toast]);
  useEffect(() => { void load(); }, [load]);

  const save = async () => {
    if (!draft) return;
    const ports = draft.ports.split(/[,\s]+/).filter(Boolean).map(Number);
    try {
      await api("projects.save", {
        id: draft.id ?? null, name: draft.name, folder: draft.folder, editorCmd: draft.editorCmd, pinned: draft.pinned,
        terminalCmds: draft.terminals.split("\n").map((s) => s.trim()).filter(Boolean),
        ports: ports.map((n) => (Number.isFinite(n) ? n : 0)),
      });
      setDraft(null);
      await load();
    } catch (e) { toast(e); }
  };

  const start = async (p: Project) => {
    setBusy(p.id);
    try {
      const r = await api<StartResult>("projects.start", { id: p.id });
      r.warnings.forEach(notify);
      const bad = r.steps.filter((s) => !s.ok);
      if (bad.length) toast(new Error(bad.map((s) => `${s.what}: ${s.error}`).join(" · ")));
      else notify(`Started ${p.name}`);
    } catch (e) { toast(e); } finally { setBusy(null); }
  };

  const pin = (p: Project) => api("projects.setPinned", { id: p.id, pinned: !p.pinned }).then(load).catch(toast);
  const remove = async () => {
    if (!del) return;
    try { await api("projects.delete", { id: del.id }); setDel(null); await load(); } catch (e) { toast(e); }
  };

  const ordered = [...projects].sort((x, y) => Number(y.pinned) - Number(x.pinned));
  const selected = projects.find((p) => p.id === sel) ?? null;
  useShortcut("ctrl+n", () => setDraft({ ...blank }));
  useShortcut("delete", () => selected && setDel(selected), !!selected && !del && !draft);

  return (
    <Page title="Projects" actions={<Button kind="primary" onClick={() => setDraft({ ...blank })}>New project</Button>}>
      {draft && (
        <div className="fixed inset-0 z-50 grid place-items-center bg-black/55 p-4 backdrop-blur-sm" onMouseDown={(e) => e.target === e.currentTarget && setDraft(null)}
          onKeyDown={(e) => e.key === "Escape" && setDraft(null)}>
          <section role="dialog" aria-modal="true" aria-label={draft.id ? "Edit project" : "New project"}
            className="glass grid max-h-full w-full max-w-[640px] gap-4 overflow-y-auto rounded-card p-6">
            <div>
              <h2 className="text-[18px] font-semibold">{draft.id ? "Edit project" : "New project"}</h2>
              <p className="mt-0.5 text-[12px] text-muted">One click later your editor, terminals and port checks are up.</p>
            </div>
            <div className="grid gap-3 sm:grid-cols-2">
              <Label text="Name"><input autoFocus className={inputCls} value={draft.name} placeholder="My app" onChange={(e) => setDraft({ ...draft, name: e.target.value })} /></Label>
              <Label text="Editor command (blank = Settings default)"><input className={inputCls} value={draft.editorCmd} placeholder="code" onChange={(e) => setDraft({ ...draft, editorCmd: e.target.value })} /></Label>
            </div>
            <Label text="Folder"><PathField value={draft.folder} onChange={(v) => setDraft({ ...draft, folder: v })} placeholder="Click Browse… to pick your project folder" /></Label>
            <Label text="Terminal commands (one per line, each opens its own terminal in the folder)">
              <textarea className={areaCls} rows={3} value={draft.terminals} placeholder={"npm run dev\ndocker compose up"} onChange={(e) => setDraft({ ...draft, terminals: e.target.value })} />
            </Label>
            <Label text="Ports to check (comma separated)"><input className={inputCls} value={draft.ports} placeholder="3000, 5432" onChange={(e) => setDraft({ ...draft, ports: e.target.value })} /></Label>
            <label className="flex items-center gap-2 text-muted"><input type="checkbox" checked={draft.pinned} onChange={(e) => setDraft({ ...draft, pinned: e.target.checked })} /> Pin to Home</label>
            <div className="flex justify-end gap-2">
              <Button onClick={() => setDraft(null)}>Cancel</Button>
              <Button kind="primary" disabled={!draft.name.trim() || !draft.folder.trim()} onClick={save}>Save project</Button>
            </div>
          </section>
        </div>
      )}

      {projects.length === 0 ? (
        <Empty title="No projects yet" action={<Button kind="primary" onClick={() => setDraft({ ...blank })}>Create your first project</Button>}>
          Create one to launch your editor, terminals and port checks in one click.
        </Empty>
      ) : (
        <>
          <p className="mb-3 text-[13px] text-muted">{projects.length} project{projects.length > 1 ? "s" : ""} · click one to select it, Delete removes it, Ctrl+N adds a new one</p>
          <div className="grid grid-cols-[repeat(auto-fill,minmax(320px,1fr))] gap-4">
            {ordered.map((p) => (
              <TiltCard key={p.id} className={`flex flex-col p-5 ${sel === p.id ? "ring-1 ring-accent/70" : ""}`} onClick={() => setSel(p.id)}>
                <div className="flex items-center gap-2">
                  <h2 className="flex-1 truncate text-[17px] font-semibold">{p.name}</h2>
                  {p.pinned && <Tag tone="accent">pinned</Tag>}
                </div>
                <p className="mt-1 truncate text-[12px] text-muted" title={p.folder}>{p.folder}</p>
                <div className="mt-3 flex flex-wrap gap-1.5 text-[12px]">
                  <Tag>{p.editorCmd || "default editor"}</Tag>
                  {p.terminalCmds.length > 0 && <Tag>{p.terminalCmds.length} terminal{p.terminalCmds.length > 1 ? "s" : ""}</Tag>}
                  {p.ports.map((n) => <Tag key={n}>:{n}</Tag>)}
                </div>
                <div className="mt-auto flex flex-wrap items-center gap-2 pt-4 [&_button]:!h-8 [&_button]:!px-3.5 [&_button]:!text-[13px]">
                  <Button kind="primary" disabled={busy === p.id} onClick={() => start(p)}>{busy === p.id ? "Starting…" : "Start"}</Button>
                  <Button onClick={() => setDraft(toDraft(p))}>Edit</Button>
                  <Button onClick={() => pin(p)}>{p.pinned ? "Unpin" : "Pin"}</Button>
                  <span className="flex-1" />
                  <Button kind="danger" onClick={() => setDel(p)}>Delete</Button>
                </div>
              </TiltCard>
            ))}
          </div>
        </>
      )}

      <Confirm open={!!del} title={`Delete “${del?.name}”?`} message="Removes the saved project from NOVA. Your folder and files are not touched."
        onConfirm={remove} onCancel={() => setDel(null)} />
    </Page>
  );
}
