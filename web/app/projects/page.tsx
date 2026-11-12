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

  const selected = projects.find((p) => p.id === sel) ?? null;
  useShortcut("ctrl+n", () => setDraft({ ...blank }));
  useShortcut("delete", () => selected && setDel(selected), !!selected && !del && !draft);

  return (
    <Page title="Projects" actions={<Button kind="primary" onClick={() => setDraft({ ...blank })}>New project</Button>}>
      {draft && (
        <section className="glass mb-5 grid max-w-3xl gap-3 rounded-card p-5">
          <h2 className="text-[16px] font-semibold">{draft.id ? "Edit project" : "New project"}</h2>
          <div className="grid grid-cols-2 gap-3">
            <Label text="Name"><input className={inputCls} value={draft.name} onChange={(e) => setDraft({ ...draft, name: e.target.value })} /></Label>
            <Label text="Folder"><PathField value={draft.folder} onChange={(v) => setDraft({ ...draft, folder: v })} placeholder="Click Browse… to pick your project folder" /></Label>
            <Label text="Editor command (blank = default from Settings)"><input className={inputCls} value={draft.editorCmd} placeholder="code" onChange={(e) => setDraft({ ...draft, editorCmd: e.target.value })} /></Label>
            <Label text="Ports to check (comma separated)"><input className={inputCls} value={draft.ports} placeholder="3000, 5432" onChange={(e) => setDraft({ ...draft, ports: e.target.value })} /></Label>
          </div>
          <Label text="Terminal commands (one per line, each opens its own terminal in the folder)">
            <textarea className={areaCls} rows={3} value={draft.terminals} placeholder={"npm run dev\ndocker compose up"} onChange={(e) => setDraft({ ...draft, terminals: e.target.value })} />
          </Label>
          <label className="flex items-center gap-2 text-muted"><input type="checkbox" checked={draft.pinned} onChange={(e) => setDraft({ ...draft, pinned: e.target.checked })} /> Pin to Home</label>
          <div className="flex gap-2"><Button kind="primary" onClick={save}>Save</Button><Button onClick={() => setDraft(null)}>Cancel</Button></div>
        </section>
      )}

      <div className="grid max-w-5xl grid-cols-2 gap-4">
        {projects.length === 0 && !draft && <Empty className="col-span-2" title="No projects yet">Create one to launch your editor, terminals and port checks in one click.</Empty>}
        {projects.map((p) => (
          <TiltCard key={p.id} className={`p-5 ${sel === p.id ? "ring-1 ring-accent/70" : ""}`} onClick={() => setSel(p.id)}>
            <div className="flex items-center gap-2">
              <h2 className="flex-1 truncate text-[17px] font-semibold">{p.name}</h2>
              {p.pinned && <Tag tone="accent">pinned</Tag>}
            </div>
            <p className="mt-1 truncate text-[12px] text-muted">{p.folder}</p>
            <div className="mt-2 flex flex-wrap gap-1.5 text-[12px]">
              <Tag>{p.editorCmd || "default editor"}</Tag>
              {p.terminalCmds.length > 0 && <Tag>{p.terminalCmds.length} terminal{p.terminalCmds.length > 1 ? "s" : ""}</Tag>}
              {p.ports.map((n) => <Tag key={n}>:{n}</Tag>)}
            </div>
            <div className="mt-4 flex gap-2">
              <Button kind="primary" disabled={busy === p.id} onClick={() => start(p)}>{busy === p.id ? "Starting…" : "Start"}</Button>
              <Button onClick={() => setDraft(toDraft(p))}>Edit</Button>
              <Button onClick={() => pin(p)}>{p.pinned ? "Unpin" : "Pin"}</Button>
              <Button kind="danger" onClick={() => setDel(p)}>Delete</Button>
            </div>
          </TiltCard>
        ))}
      </div>

      <p className="mt-4 text-[12px] text-muted/70">Click a project to select it, then press Delete to remove it. Ctrl+N creates a new one.</p>
      <Confirm open={!!del} title={`Delete “${del?.name}”?`} message="Removes the saved project from NOVA. Your folder and files are not touched."
        onConfirm={remove} onCancel={() => setDel(null)} />
    </Page>
  );
}
