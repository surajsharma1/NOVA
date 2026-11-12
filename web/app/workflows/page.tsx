"use client";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";
import { Button } from "@/components/Button";
import { Confirm } from "@/components/Confirm";
import { StepCard } from "@/components/workflows/StepCard";
import { Empty, Label, Page, Tag, areaCls, inputCls } from "@/components/ui";
import { api } from "@/lib/bridge";
import { useInterval } from "@/lib/hooks";
import { useShortcut } from "@/lib/shortcuts";
import { useNotify, useToast } from "@/lib/toast";
import type { Project, Recipe, RunStatus, Step, Workflow } from "@/lib/types";
import { KINDS, problem, summary } from "@/lib/workflowText";

type Draft = { id: number | null; name: string; description: string; steps: Step[]; builtin: boolean };
const icon = { info: "•", ok: "✓", warn: "!", error: "✗" };
const tone = { info: "text-muted", ok: "text-ok", warn: "text-amber-400", error: "text-danger" };
const pill = (s: RunStatus["status"]) => (s === "ok" ? "ok" : s === "running" ? "accent" : s === "stopped" ? "muted" : "danger");
const label = { running: "Running…", ok: "All done", partial: "Finished, but some steps didn’t work", failed: "Stopped — a step didn’t work", stopped: "Stopped by you" };

export default function WorkflowsPage() {
  const router = useRouter();
  const toast = useToast(), notify = useNotify();
  const [list, setList] = useState<Workflow[]>([]);
  const [projects, setProjects] = useState<Project[]>([]);
  const [recipes, setRecipes] = useState<Recipe[]>([]);
  const [d, setD] = useState<Draft | null>(null);
  const [dirty, setDirty] = useState(false);
  const [adding, setAdding] = useState(false);
  const [errors, setErrors] = useState<string[]>([]);
  const [run, setRun] = useState<RunStatus | null>(null);
  const [confirm, setConfirm] = useState(false);
  const [help, setHelp] = useState(true);
  const [adv, setAdv] = useState(false);
  const [json, setJson] = useState("");
  const logEnd = useRef<HTMLDivElement>(null);

  const load = useCallback(async () => {
    try {
      const [w, p, r] = await Promise.all([api<Workflow[]>("workflows.list"), api<Project[]>("projects.list"), api<Recipe[]>("workflows.templates")]);
      setList(w); setProjects(p); setRecipes(r);
    } catch (e) { toast(e); }
  }, [toast]);
  useEffect(() => {
    void load();
    try { setHelp(localStorage.getItem("nova.wf.help") !== "0"); } catch { /* storage may be unavailable */ }
    api<RunStatus | null>("workflows.status").then((r) => r && setRun(r)).catch(() => {});
  }, [load]);

  const poll = useCallback(async () => {
    if (!run) return;
    try {
      const since = run.log.length;
      const r = await api<RunStatus>("workflows.status", { runId: run.runId, since });
      setRun((o) => (o && o.runId === r.runId && o.log.length === since ? { ...r, log: [...o.log, ...r.log] } : o));
    } catch (e) { toast(e); }
  }, [run, toast]);
  useInterval(poll, run?.status === "running" ? 500 : null);
  useEffect(() => logEnd.current?.scrollIntoView({ block: "end" }), [run?.log.length]);

  const edit = (patch: Partial<Draft>) => { setD((o) => (o ? { ...o, ...patch } : o)); setDirty(true); setErrors([]); };
  const open = (w: Workflow) => { setD({ id: w.id, name: w.name, description: w.description, steps: w.steps, builtin: w.builtin }); setDirty(false); setErrors([]); setAdv(false); };
  const fromRecipe = (r: Recipe | null) => {
    const steps = (r?.steps ?? []).map((s) => (s.type === "start_project" && !s.project ? { ...s, project: projects[0]?.name ?? "" } : { ...s }));
    setD({ id: null, name: r?.name ?? "", description: r?.about ?? "", steps, builtin: false }); setDirty(true); setErrors([]); setAdv(false);
  };
  const setStep = (i: number, s: Step) => edit({ steps: d!.steps.map((x, j) => (j === i ? s : x)) });
  const move = (i: number, dir: -1 | 1) => { const a = [...d!.steps]; [a[i], a[i + dir]] = [a[i + dir], a[i]]; edit({ steps: a }); };

  const issues = d ? d.steps.map((s, i) => problem(s, projects) && `Step ${i + 1}: ${problem(s, projects)}`).filter(Boolean) as string[] : [];
  const save = async (): Promise<number | null> => {
    if (!d) return null;
    if (!d.name.trim()) { setErrors(["Give your workflow a name."]); return null; }
    if (d.steps.length === 0) { setErrors(["Add at least one step."]); return null; }
    if (issues.length) { setErrors(issues); return null; }
    try {
      const { id } = await api<{ id: number }>("workflows.save", { id: d.id, name: d.name, description: d.description, steps: d.steps });
      setD({ ...d, id }); setDirty(false); setErrors([]); await load(); notify("Saved");
      return id;
    } catch (e) { setErrors([(e as Error).message]); return null; }
  };
  const start = async (id: number) => {
    try { const { runId } = await api<{ runId: number }>("workflows.run", { id }); setRun({ runId, workflowId: id, name: d?.name ?? "", status: "running", log: [], total: 0 }); }
    catch (e) { toast(e); }
  };
  const runNow = async () => { const id = await save(); if (id) await start(id); };
  const remove = async () => {
    setConfirm(false);
    try { await api("workflows.delete", { id: d!.id }); setD(null); await load(); } catch (e) { toast(e); }
  };
  const saveCopy = () => { if (d) { setD({ ...d, id: null, name: `${d.name} (copy)`, builtin: false }); setDirty(true); } };
  const applyJson = () => {
    try { const v = JSON.parse(json); if (!Array.isArray(v)) throw new Error("Steps must be a list"); edit({ steps: v }); setAdv(false); }
    catch (e) { setErrors([`That isn’t valid: ${(e as Error).message}`]); }
  };

  useShortcut("ctrl+n", () => fromRecipe(null));
  useShortcut("ctrl+s", () => void save(), d !== null);
  useShortcut("ctrl+enter", () => void runNow(), d !== null && run?.status !== "running");
  useShortcut("delete", () => setConfirm(true), !!d && d.id !== null && !d.builtin && !confirm);

  const running = run?.status === "running";
  const needsSetup = (w: Workflow) => w.steps.some((s) => problem(s, projects));

  return (
    <Page title="Workflows" actions={<Button kind="primary" onClick={() => fromRecipe(null)}>New workflow</Button>}>
      {help && (
        <section className="glass mb-5 max-w-5xl rounded-card p-5">
          <div className="flex items-start gap-3">
            <div className="flex-1">
              <h2 className="text-[16px] font-semibold">What is a workflow?</h2>
              <p className="mt-1 text-[14px] text-muted">A workflow is a <b className="text-ink">to-do list that NOVA does for you with one click</b> — for example: open your project, wait until it has started, then open it in your browser.</p>
              <ol className="mt-2 list-inside list-decimal text-[13px] text-muted"><li>Pick a ready-made recipe below, or press <b className="text-ink">New workflow</b>.</li><li>Add the steps you want, in order (you can move or remove them).</li><li>Press <b className="text-ink">Run now</b> and watch it happen.</li></ol>
            </div>
            <button className="cursor-pointer text-muted hover:text-ink" onClick={() => { setHelp(false); try { localStorage.setItem("nova.wf.help", "0"); } catch { /* ignore */ } }}>Got it ✕</button>
          </div>
        </section>
      )}

      <div className="grid max-w-6xl grid-cols-[270px_1fr] gap-5">
        <div className="flex flex-col gap-2">
          <h3 className="text-[12px] uppercase tracking-wider text-muted">Your workflows</h3>
          {list.map((w) => (
            <button key={w.id} onClick={() => open(w)} className={`cursor-pointer rounded-btn border p-3 text-left transition-colors duration-150 ${d?.id === w.id ? "border-accent/60 bg-accent/10" : "glass border-transparent hover:bg-raised/50"}`}>
              <div className="flex items-center gap-2"><span className="flex-1 truncate font-semibold">{w.name}</span>{needsSetup(w) && <Tag tone="danger">needs setup</Tag>}</div>
              <div className="mt-0.5 text-[12px] text-muted">{w.steps.length} step{w.steps.length === 1 ? "" : "s"}{w.builtin ? " · ready-made" : ""}</div>
            </button>
          ))}
        </div>

        <div className="flex min-w-0 flex-col gap-4">
          {!d ? (
            <>
              <h3 className="text-[12px] uppercase tracking-wider text-muted">Start from a ready-made recipe</h3>
              <div className="grid grid-cols-2 gap-3">
                {recipes.map((r) => (
                  <button key={r.id} onClick={() => fromRecipe(r)} className="glass cursor-pointer rounded-card p-4 text-left transition-colors duration-150 hover:bg-raised/50">
                    <div className="text-[22px]">{r.icon}</div><div className="mt-1 font-semibold">{r.name}</div><div className="text-[13px] text-muted">{r.about}</div>
                  </button>
                ))}
              </div>
              <p className="text-[13px] text-muted">Or pick one of your workflows on the left to edit or run it.</p>
            </>
          ) : (
            <section className="glass grid gap-4 rounded-card p-5">
              <div className="grid grid-cols-2 gap-3">
                <Label text="Name"><input className={inputCls} value={d.name} onChange={(e) => edit({ name: e.target.value })} placeholder="e.g. Start my day" /></Label>
                <Label text="What is it for? (optional)"><input className={inputCls} value={d.description} onChange={(e) => edit({ description: e.target.value })} /></Label>
              </div>

              <div className="grid gap-3">
                {d.steps.length === 0 && <Empty className="!min-h-[20vh]" title="No steps yet">Press “Add a step”.</Empty>}
                {d.steps.map((s, i) => <StepCard key={i} step={s} index={i} total={d.steps.length} projects={projects} onChange={(x) => setStep(i, x)} onMove={(dir) => move(i, dir)} onRemove={() => edit({ steps: d.steps.filter((_, j) => j !== i) })} />)}
                {d.steps.some((s) => s.type === "start_project") && projects.length === 0 && (
                  <button className="cursor-pointer text-left text-[13px] text-accent" onClick={() => router.push("/projects/")}>You haven’t saved any projects yet → create one on the Projects page</button>)}
                <div>
                  <Button onClick={() => setAdding(!adding)}>{adding ? "Close" : "+ Add a step"}</Button>
                  {adding && (
                    <div className="mt-3 grid grid-cols-2 gap-2">
                      {KINDS.map((k) => (
                        <button key={k.type} onClick={() => { edit({ steps: [...d.steps, k.make(projects)] }); setAdding(false); }} className="cursor-pointer rounded-btn border border-line bg-raised/40 p-3 text-left transition-colors duration-150 hover:border-accent/60 hover:bg-raised">
                          <div className="font-medium">{k.icon} {k.title}</div><div className="text-[12px] text-muted">{k.about}</div></button>
                      ))}
                    </div>)}
                </div>
              </div>

              {d.steps.length > 0 && (
                <div className="rounded-btn bg-black/25 p-3">
                  <div className="mb-1 text-[12px] uppercase tracking-wider text-muted">What will happen when you press Run</div>
                  <ol className="list-inside list-decimal text-[14px]">{d.steps.map((s, i) => <li key={i}>{summary(s)}{s.continue_on_error ? <span className="text-muted"> (carries on if it fails)</span> : null}</li>)}</ol>
                </div>
              )}
              {errors.length > 0 && <ul className="rounded-btn border border-danger/50 bg-danger/10 p-3 text-[13px] text-danger">{errors.map((e, i) => <li key={i}>{e}</li>)}</ul>}

              <div className="flex flex-wrap items-center gap-2">
                <Button kind="primary" disabled={running} onClick={runNow}>▶ Run now</Button>
                <Button onClick={save} disabled={!dirty && d.id !== null}>{dirty || d.id === null ? "Save" : "Saved ✓"}</Button>
                {d.id !== null && <Button onClick={saveCopy}>Save as a copy</Button>}
                {d.id !== null && !d.builtin && <Button kind="danger" onClick={() => setConfirm(true)}>Delete</Button>}
                <span className="flex-1" />
                <button className="cursor-pointer text-[12px] text-muted hover:text-ink" onClick={() => { setJson(JSON.stringify(d.steps, null, 2)); setAdv(!adv); }}>{adv ? "Hide" : "Advanced: edit as code"}</button>
              </div>
              {adv && (<div className="grid gap-2"><textarea className={`${areaCls} font-mono text-[12.5px]`} rows={10} spellCheck={false} value={json} onChange={(e) => setJson(e.target.value)} /><div><Button onClick={applyJson}>Apply code</Button></div></div>)}
            </section>
          )}

          {run && (
            <section className="glass rounded-card p-5">
              <div className="flex items-center gap-3">
                <h2 className="flex-1 text-[16px] font-semibold">{run.name}</h2>
                <Tag tone={pill(run.status)}>{label[run.status]}</Tag>
                {running && <Button kind="danger" className="!h-8" onClick={() => api("workflows.stop", { runId: run.runId }).catch(toast)}>Stop</Button>}
              </div>
              <div className="mt-3 max-h-72 overflow-y-auto rounded-btn bg-black/30 p-3 text-[13px] leading-relaxed">
                {run.log.length === 0 && <span className="text-muted">Starting…</span>}
                {run.log.map((l, i) => <div key={i} className={tone[l.level]}><span className="mr-2 inline-block w-3 text-center">{icon[l.level]}</span>{l.message}</div>)}
                <div ref={logEnd} />
              </div>
            </section>
          )}
        </div>
      </div>
      <Confirm open={confirm} title="Delete this workflow?" message="It is removed from NOVA. Nothing on your computer changes." onConfirm={remove} onCancel={() => setConfirm(false)} />
    </Page>
  );
}
