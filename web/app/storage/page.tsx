"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import { Button } from "@/components/Button";
import { Confirm } from "@/components/Confirm";
import { Page, Tag } from "@/components/ui";
import { api } from "@/lib/bridge";
import { useInterval } from "@/lib/hooks";
import { bytes } from "@/lib/format";
import { useToast } from "@/lib/toast";
import { FileExplorer } from "@/components/storage/FileExplorer";
import { HealthPanel } from "@/components/storage/HealthPanel";
import type { CleanItem, Disk, StorageHealth, StorageJob } from "@/lib/types";

const bar = { ok: "bg-ok", warn: "bg-amber-400", high: "bg-orange-500", critical: "bg-danger" };
const lvl = { info: "text-muted", ok: "text-ok", warn: "text-amber-400", error: "text-danger" };
const NOT_PRESELECTED = new Set(["flatpak", "docker_images"]);   // everything else that isn't risky starts ticked

export default function StoragePage() {
  const toast = useToast();
  const [disks, setDisks] = useState<Disk[]>([]);
  const [items, setItems] = useState<CleanItem[]>([]);
  const [sel, setSel] = useState<Set<string>>(new Set());
  const [problem, setProblem] = useState<string | null>(null);
  const [job, setJob] = useState<StorageJob | null>(null);
  const [sizes, setSizes] = useState<Record<string, number | null>>({});
  const [notes, setNotes] = useState<Record<string, string>>({});
  const [health, setHealth] = useState<StorageHealth | null>(null);
  const [confirm, setConfirm] = useState<null | "clean" | "emergency">(null);
  const logEnd = useRef<HTMLDivElement>(null);

  const loadDisks = useCallback(() => api<{ drives: Disk[] }>("storage.disks").then((d) => setDisks(d.drives)).catch(toast), [toast]);
  useEffect(() => {
    void loadDisks();
    api<CleanItem[]>("storage.catalog").then((c) => { setItems(c); setSel(new Set(c.filter((i) => !i.risky && !NOT_PRESELECTED.has(i.id)).map((i) => i.id))); }).catch(toast);
    api<{ problem: string | null }>("storage.helper").then((h) => setProblem(h.problem)).catch(toast);
    api<StorageJob>("storage.job").then((j) => { setJob(j); applyResult(j); }).catch(() => {});
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  useInterval(loadDisks, 15000);

  const applyResult = (j: StorageJob) => {
    const s: Record<string, number | null> = { ...(j.result.sizes ?? {}) };
    for (const [k, v] of Object.entries(j.result.rootSizes ?? {})) if (typeof v === "number") s[k] = v;
    setSizes((o) => ({ ...o, ...s }));
    if (j.result.rootNotes) setNotes(j.result.rootNotes);
    if (j.result.health) setHealth(j.result.health);
  };

  const poll = useCallback(async () => {
    if (!job) return;
    try {
      const since = job.log.length;
      const j = await api<StorageJob>("storage.job", { jobId: job.jobId, since });
      setJob((o) => (o && o.jobId === j.jobId && o.log.length === since ? { ...j, log: [...o.log, ...j.log] } : o));
      if (j.status !== "running") { applyResult(j); void loadDisks(); }
    } catch (e) { toast(e); }
  }, [job, toast, loadDisks]);
  useInterval(poll, job?.status === "running" ? 500 : null);
  useEffect(() => logEnd.current?.scrollIntoView({ block: "end" }), [job?.log.length]);

  const start = async (kind: "scan" | "clean", actions: string[] = [], dry = false, deep = false) => {
    try {
      const { jobId } = await api<{ jobId: number }>("storage.start", { kind, actions, dry, deep });
      setJob({ jobId, kind, dry, status: "running", freed: 0, log: [], total: 0, result: {} });
    } catch (e) { toast(e); }
  };
  const running = job?.status === "running";
  const chosen = [...sel];
  const toggle = (id: string) => setSel((s) => { const n = new Set(s); if (n.has(id)) n.delete(id); else n.add(id); return n; });
  const emergency = items.filter((i) => !i.risky).map((i) => i.id);

  const group = (title: string, root: boolean) => (
    <section className="glass rounded-card p-5">
      <div className="mb-3 flex items-center gap-2"><h2 className="flex-1 text-[16px] font-semibold">{title}</h2>{root && <Tag tone="accent">asks for admin password</Tag>}</div>
      <div className="grid gap-1.5">
        {items.filter((i) => i.root === root).map((i) => (
          <label key={i.id} className="flex cursor-pointer items-start gap-3 rounded-btn px-2 py-1.5 transition-colors duration-150 hover:bg-raised/50">
            <input type="checkbox" className="mt-1" checked={sel.has(i.id)} onChange={() => toggle(i.id)} />
            <span className="flex-1">
              <span className="font-medium">{i.label}</span>{i.risky && <span className="ml-2"><Tag tone="danger">{i.riskNote}</Tag></span>}
              <span className="block text-[12px] text-muted">{i.hint}</span>
            </span>
            <span className="font-mono text-[12px] text-muted">{typeof sizes[i.id] === "number" ? bytes(sizes[i.id] as number) : notes[i.id] ?? "—"}</span>
          </label>
        ))}
      </div>
    </section>
  );

  return (
    <Page title="Storage" actions={<Button disabled={running} onClick={() => start("scan")}>Scan</Button>}>
      <div className="grid max-w-4xl gap-4">
        <div className="grid grid-cols-[repeat(auto-fit,minmax(220px,1fr))] gap-4">
          {disks.map((d) => (
            <section key={d.mount} className="glass rounded-card p-5">
              <div className="flex items-center gap-2"><h2 className="flex-1 font-semibold">{d.mount}</h2><Tag tone={d.level === "ok" ? "ok" : d.level === "warn" ? "muted" : "danger"}>{d.percent}% used</Tag></div>
              <div className="mt-3 h-2.5 overflow-hidden rounded-full bg-raised"><div className={`h-full rounded-full transition-all duration-500 ${bar[d.level]}`} style={{ width: `${d.percent}%` }} /></div>
              <p className="mt-2 text-[12px] text-muted">{bytes(d.free)} free of {bytes(d.total)}</p>
            </section>
          ))}
        </div>

        {problem && (
          <section className="rounded-card border border-amber-400/40 bg-amber-400/10 p-4 text-[13px]">
            <b>System cleanups are locked.</b> {problem}
            <p className="mt-1 text-muted">One-time setup installs a root-owned helper with a fixed list of actions. Your user-level cleanups work without it.</p>
          </section>
        )}

        {group("Your files (no admin needed)", false)}
        {group("System (admin helper)", true)}

        <div className="flex flex-wrap gap-2">
          <Button disabled={running || chosen.length === 0} onClick={() => start("clean", chosen, true)}>Preview (nothing deleted)</Button>
          <Button kind="primary" disabled={running || chosen.length === 0} onClick={() => setConfirm("clean")}>Clean selected</Button>
          <Button kind="danger" disabled={running} onClick={() => setConfirm("emergency")}>Emergency cleanup</Button>
        </div>

        {job && (
          <section className="glass rounded-card p-5">
            <div className="flex items-center gap-3">
              <h2 className="flex-1 text-[16px] font-semibold">{job.kind === "scan" ? "Scan" : job.dry ? "Preview" : "Cleanup"}</h2>
              {job.status === "ok" && job.kind === "clean" && <Tag tone="ok">{job.dry ? "would free" : "freed"} {bytes(job.freed)}</Tag>}
              <Tag tone={job.status === "ok" ? "ok" : job.status === "running" ? "accent" : job.status === "failed" ? "danger" : "muted"}>{job.status}</Tag>
              {running && <Button kind="danger" className="!h-8" onClick={() => api("storage.stop", { jobId: job.jobId }).catch(toast)}>Stop</Button>}
            </div>
            <div className="mt-3 max-h-64 overflow-y-auto rounded-btn bg-black/30 p-3 font-mono text-[12.5px]">
              {job.log.map((l, i) => <div key={i} className={lvl[l.level]}><span className="mr-2 text-muted/60">{l.t}</span>{l.message}</div>)}
              <div ref={logEnd} />
            </div>
          </section>
        )}

        {health && <HealthPanel health={health} />}
        <FileExplorer onFreed={() => void loadDisks()} />
      </div>

      <Confirm open={confirm === "clean"} confirmText="Clean now" title="Clean the selected items?"
        message={`This permanently deletes caches, trash and system junk in ${chosen.length} categor${chosen.length === 1 ? "y" : "ies"}. Your personal files are never touched. Use Preview first if unsure.`}
        onConfirm={() => { setConfirm(null); void start("clean", chosen); }} onCancel={() => setConfirm(null)} />
      <Confirm open={confirm === "emergency"} confirmText="Run emergency cleanup" title="Emergency cleanup"
        message="Non-interactive deep cleanup: all safe categories above with the journal trimmed to 2 days. Anything marked with a warning (removing packages, kernels or snapshots) is not included. Personal files are not touched."
        onConfirm={() => { setConfirm(null); void start("clean", emergency, false, true); }} onCancel={() => setConfirm(null)} />
    </Page>
  );
}
