"use client";
import { FixAccess } from "@/components/docker/FixAccess";
import { MissingTool } from "@/components/MissingTool";
import { useCallback, useEffect, useMemo, useState } from "react";
import { Button } from "@/components/Button";
import { Confirm } from "@/components/Confirm";
import { DetailsDialog } from "@/components/docker/DetailsDialog";
import { ContainerRow, type Act } from "@/components/docker/ContainerRow";
import { ImagesTable } from "@/components/docker/ImagesTable";
import { LogsDialog } from "@/components/docker/LogsDialog";
import { Empty, Page, Tag, inputCls } from "@/components/ui";
import { api } from "@/lib/bridge";
import { useInterval } from "@/lib/hooks";
import { useNotify, useToast } from "@/lib/toast";
import type { DContainer, DImage, DOverview, DStat } from "@/lib/types";

type Ask = { title: string; message: string; confirmText: string; run: () => Promise<void> };

export default function DockerPage() {
  const toast = useToast(), notify = useNotify();
  const [ov, setOv] = useState<DOverview | null>(null);
  const [stats, setStats] = useState<Record<string, DStat>>({});
  const [q, setQ] = useState("");
  const [showStopped, setShowStopped] = useState(true);
  const [busy, setBusy] = useState<Set<string>>(new Set());
  const [ask, setAsk] = useState<Ask | null>(null);
  const [logs, setLogs] = useState<string | null>(null);
  const [details, setDetails] = useState<string | null>(null);
  const [tab, setTab] = useState<"containers" | "images">("containers");
  const [open, setOpen] = useState<Record<string, boolean>>({});

  const load = useCallback(() => api<DOverview>("docker.overview").then(setOv).catch((e) => setOv({ status: "error", message: e.message, containers: [], images: [], usage: [] })), []);
  const loadStats = useCallback(() => api<Record<string, DStat>>("docker.stats").then(setStats).catch(() => {}), []);
  useEffect(() => { void load(); void loadStats(); }, [load, loadStats]);
  useInterval(load, 5000);
  useInterval(loadStats, 8000);

  const mark = (id: string, on: boolean) => setBusy((s) => { const n = new Set(s); if (on) n.add(id); else n.delete(id); return n; });
  const run = async (id: string, action: string, force = false, quiet = false) => {
    mark(id, true);
    try { const r = await api<{ message: string }>("docker.action", { action, id, force }); if (!quiet) notify(`${id}: ${r.message}`); }
    catch (e) { toast(e); } finally { mark(id, false); await load(); }
  };

  const onAct = (a: Act, c: DContainer) => {
    if (a === "logs") return setLogs(c.name);
    if (a === "details") return setDetails(c.name);
    if (a === "shell") return void api("docker.shell", { id: c.name }).then(() => notify("Opening a terminal…")).catch(toast);
    if (a === "kill") return setAsk({ title: `Kill “${c.name}”?`, confirmText: "Kill now", message: "Stops it immediately without letting it shut down cleanly. Unsaved data inside may be lost.", run: () => run(c.name, "kill") });
    if (a === "rm") {
      const running = c.state === "running" || c.state === "paused";
      return setAsk({ title: `Remove “${c.name}”?`, confirmText: running ? "Force remove" : "Remove",
        message: running ? "It is running. Force remove stops it and deletes the container (its saved volumes are kept)." : "Deletes this stopped container (its saved volumes are kept).",
        run: () => run(c.name, "rm", running) });
    }
    void run(c.name, a);
  };

  const removeImage = (i: DImage) => {
    const ref = i.dangling ? i.id : `${i.repo}:${i.tag}`;
    setAsk({ title: `Remove image “${i.dangling ? i.id : ref}”?`, confirmText: i.usedBy ? "Force remove" : "Remove",
      message: i.usedBy ? `${i.usedBy} container(s) use this image. Force remove deletes the image name; running containers keep working until recreated.` : "Deletes this image from your computer. You can download it again later.",
      run: () => run(ref, "rmi", i.usedBy > 0) });
  };
  const bulk = (cs: DContainer[], action: "start" | "stop" | "restart", label: string) => setAsk({
    title: `${action[0].toUpperCase() + action.slice(1)} ${cs.length} container${cs.length > 1 ? "s" : ""}?`, confirmText: label,
    message: cs.map((c) => c.name).join(", "), run: async () => { for (const c of cs) await run(c.name, action, false, true); notify(`${label} finished`); } });
  const prune = (what: "containers" | "images") => setAsk({
    title: what === "containers" ? "Remove all stopped containers?" : "Remove unused (unnamed) images?", confirmText: "Clean up",
    message: what === "containers" ? "Deletes every container that is not running. Volumes are kept." : "Deletes images that have no name and no container. Named images are kept.",
    run: async () => { try { notify((await api<{ message: string }>("docker.prune", { what })).message); } catch (e) { toast(e); } await load(); } });

  const list = (ov?.containers ?? []).filter((c) => (showStopped || c.state === "running") && `${c.name} ${c.image} ${c.project}`.toLowerCase().includes(q.toLowerCase()));
  const groups = useMemo(() => {
    const m = new Map<string, DContainer[]>();
    list.forEach((c) => m.set(c.project || "Other containers", [...(m.get(c.project || "Other containers") ?? []), c]));
    return [...m.entries()];
  }, [list]);
  const cpu = Object.values(stats).reduce((a, s) => a + s.cpu, 0);
  const usage = (t: string) => ov?.usage.find((u) => u.type === t);
  const stoppedCount = (ov?.containers ?? []).filter((c) => c.state !== "running").length;

  const tile = (label: string, big: string, sub: string) => (
    <div className="glass rounded-card p-4"><div className="text-[12px] text-muted">{label}</div><div className="mt-1 text-[22px] font-bold">{big}</div><div className="text-[12px] text-muted">{sub}</div></div>
  );

  return (
    <Page title="Docker" actions={<Tag tone={ov?.status === "ok" ? "ok" : "danger"}>{ov ? (ov.status === "ok" ? "connected" : ov.status) : "checking…"}</Tag>}>
      {ov && ov.status !== "ok" ? (
        <Empty tone="error" title="Docker isn’t available" action={<>
          {ov.status === "missing" && <MissingTool id="docker" onFixed={load} />}
          {(ov.status === "stopped" || ov.status === "permission") && <FixAccess onDone={load} />}
          <Button onClick={load}>Try again</Button></>}>{ov.message}</Empty>
      ) : (
        <div className="grid max-w-6xl gap-4">
          <div className="grid grid-cols-4 gap-3">
            {tile("Containers", ov?.message ?? "…", `${ov?.containers.length ?? 0} total`)}
            {tile("Right now", `${cpu.toFixed(0)}% CPU`, `${Object.keys(stats).length} running measured`)}
            {tile("Images", usage("Images")?.size ?? "…", `${usage("Images")?.reclaimable ?? ""} reclaimable`)}
            {tile("Volumes", usage("Local Volumes")?.size ?? "…", `${usage("Local Volumes")?.total ?? ""} volumes (never auto-deleted)`)}
          </div>

          <div className="flex flex-wrap items-center gap-2">
            {(["containers", "images"] as const).map((t) => (
              <button key={t} onClick={() => setTab(t)} className={`cursor-pointer rounded-btn border px-4 py-1.5 capitalize transition-colors duration-150 ${tab === t ? "border-accent bg-accent/20" : "border-line hover:bg-raised"}`}>
                {t} {t === "containers" ? `(${ov?.containers.length ?? 0})` : `(${ov?.images.length ?? 0})`}</button>
            ))}
            <input className={`${inputCls} !h-9 max-w-60`} placeholder="Search…" value={q} onChange={(e) => setQ(e.target.value)} />
            {tab === "containers" && <label className="flex cursor-pointer items-center gap-1.5 text-[13px] text-muted"><input type="checkbox" checked={showStopped} onChange={(e) => setShowStopped(e.target.checked)} />show stopped</label>}
            <span className="flex-1" />
            {tab === "containers"
              ? <Button className="!h-9" disabled={stoppedCount === 0} onClick={() => prune("containers")}>Remove stopped ({stoppedCount})</Button>
              : <Button className="!h-9" onClick={() => prune("images")}>Remove unused images</Button>}
          </div>

          {tab === "containers" ? (
            <div className="grid gap-3">
              {groups.length === 0 && (
                !ov ? <Empty>Loading…</Empty>
                  : ov.containers.length === 0 ? <Empty title="No containers yet">Containers you create with Docker or Compose will appear here.</Empty>
                  : q ? <Empty title="No matches">Nothing matches “{q}”. Try a shorter word.</Empty>
                  : <Empty title="Nothing is running">Turn on “show stopped” to see stopped containers.</Empty>)}
              {groups.map(([name, cs]) => {
                const running = cs.filter((c) => c.state === "running"), stopped = cs.filter((c) => c.state !== "running");
                const collapsed = open[name] === false;
                return (
                  <section key={name} className="glass overflow-hidden rounded-card">
                    <div className="flex items-center gap-3 px-3 py-2.5">
                      <button className="flex min-w-0 flex-1 cursor-pointer items-center gap-2 text-left" onClick={() => setOpen({ ...open, [name]: collapsed })}>
                        <span className="text-muted">{collapsed ? "▸" : "▾"}</span><span className="truncate font-semibold">{name}</span>
                        <Tag tone={running.length ? "ok" : "muted"}>{running.length}/{cs.length} running</Tag></button>
                      {stopped.length > 0 && <Button className="!h-8 !px-3 !text-[12px]" onClick={() => bulk(stopped, "start", "Start all")}>Start all</Button>}
                      {running.length > 0 && <Button className="!h-8 !px-3 !text-[12px]" onClick={() => bulk(running, "restart", "Restart all")}>Restart all</Button>}
                      {running.length > 0 && <Button kind="danger" className="!h-8 !px-3 !text-[12px]" onClick={() => bulk(running, "stop", "Stop all")}>Stop all</Button>}
                    </div>
                    {!collapsed && (ov?.services ?? []).filter((sv) => sv.project === name && sv.containers.length === 0).map((sv) => (
                      <div key={sv.service} className="flex items-center gap-2 border-t border-line px-3 py-2 text-[13px] text-muted">
                        <span className="font-medium">{sv.service}</span><Tag tone="muted">not created</Tag><span className="text-[11px]">defined in compose file; run “docker compose up” to create it</span></div>))}
                    {!collapsed && cs.map((c) => <ContainerRow key={c.id} c={c} stat={stats[c.id]} busy={busy.has(c.name)} onAct={onAct} />)}
                  </section>
                );
              })}
            </div>
          ) : (
            <ImagesTable images={(ov?.images ?? []).filter((i) => `${i.repo}:${i.tag}`.toLowerCase().includes(q.toLowerCase()))} busyId={[...busy][0] ?? null} onRemove={removeImage} />
          )}
          <p className="text-[11px] text-muted/70">Refreshes every 5 seconds. Removing deletes Docker containers/images only — volumes (your databases) are never touched here.</p>
        </div>
      )}
      {logs && <LogsDialog name={logs} onClose={() => setLogs(null)} />}
      {details && <DetailsDialog name={details} onClose={() => setDetails(null)} />}
      <Confirm open={!!ask} title={ask?.title ?? ""} message={ask?.message ?? ""} confirmText={ask?.confirmText ?? "OK"}
        onConfirm={() => { const a = ask; setAsk(null); void a?.run(); }} onCancel={() => setAsk(null)} />
    </Page>
  );
}
