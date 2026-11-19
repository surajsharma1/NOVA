"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "@/lib/bridge";
import { Button } from "./Button";
import { FolderPicker } from "./FolderPicker";
import { inputCls } from "./ui";

export type Dep = { id: string; label: string; purpose: string; found: string | null; custom: boolean; canInstall: boolean; command: string; note: string; installOnly: boolean };
type Job = { id: string; state: "idle" | "running" | "done" | "failed"; message: string };

/** Everything the person can do about a program NOVA can't find: install it, let NOVA search for it, or point to it.
 *  Calls onFixed once NOVA can see it. */
export function MissingTool({ id, onFixed, compact = false }: { id: string; onFixed?: () => void; compact?: boolean }) {
  const [dep, setDep] = useState<Dep | null>(null);
  const [job, setJob] = useState<Job | null>(null);
  const [cands, setCands] = useState<string[] | null>(null);
  const [path, setPath] = useState("");
  const [pick, setPick] = useState(false);
  const [msg, setMsg] = useState("");
  const [open, setOpen] = useState(false);
  const fixed = useRef(onFixed);
  fixed.current = onFixed;

  const load = useCallback(() => api<Dep[]>("deps.list").then((l) => {
    const d = l.find((x) => x.id === id) ?? null;
    setDep(d);
    return d;
  }).catch((e) => setMsg(e.message)), [id]);
  useEffect(() => { void load(); }, [load]);

  useEffect(() => {      // follow a running install
    if (job?.state !== "running") return;
    const t = setInterval(async () => {
      try {
        const j = await api<Job>("deps.installStatus");
        setJob(j);
        if (j.state !== "running") { clearInterval(t); const d = await load(); if (d?.found) fixed.current?.(); }
      } catch (e) { setMsg((e as Error).message); }
    }, 1500);
    return () => clearInterval(t);
  }, [job?.state, load]);

  const run = (p: Promise<unknown>) => p.then(async () => { setMsg(""); const d = await load(); if (d?.found) fixed.current?.(); }).catch((e) => setMsg(e.message));
  const install = () => api<Job>("deps.install", { id }).then(setJob).catch((e) => setMsg(e.message));
  const search = () => api<{ found: string[] }>("deps.search", { id }).then((r) => { setCands(r.found); if (!r.found.length) setMsg("NOVA looked in the usual places and found nothing. Install it, or Locate it yourself."); else setMsg(""); }).catch((e) => setMsg(e.message));
  const copy = () => dep && navigator.clipboard?.writeText(dep.command).then(() => setMsg("Command copied. Paste it in a terminal."), () => setMsg(dep.command));

  if (!dep) return msg ? <p className="text-[13px] text-danger">{msg}</p> : null;
  const running = job?.state === "running";
  return (
    <div className={`grid gap-3 ${compact ? "" : "mt-3"}`}>
      {dep.found && dep.installOnly ? (
        <p className="text-[13px] text-muted">Ready to use.</p>
      ) : dep.found ? (
        <p className="text-[13px] text-muted">Found at <code className="select-all">{dep.found}</code>{dep.custom ? " (your choice)" : ""}.{" "}
          {dep.custom && <button className="cursor-pointer underline" onClick={() => run(api("deps.forget", { id }))}>Use the system one</button>}</p>
      ) : (
        <>
          <p className="text-[13px] text-muted">{dep.label} is needed for: {dep.purpose}. {dep.installOnly ? "It isn’t set up on this computer yet." : "NOVA can’t find it on this computer."}</p>
          <div className="flex flex-wrap gap-2">
            {dep.canInstall && <Button kind="primary" disabled={running} onClick={install}>{running ? "Installing…" : `Install ${dep.label}`}</Button>}
            {!dep.installOnly && <Button disabled={running} onClick={search}>Find it for me</Button>}
            {!dep.installOnly && <Button disabled={running} onClick={() => setOpen((o) => !o)}>Locate…</Button>}
            {dep.command && <Button disabled={running} onClick={copy}>Copy install command</Button>}
          </div>
          {dep.canInstall && <p className="text-[12px] text-muted/80">Install asks for your administrator password and runs: <code className="select-all">{dep.command}</code></p>}
          {!dep.canInstall && dep.command && <p className="text-[12px] text-muted/80">NOVA can’t install this itself here. In a terminal run: <code className="select-all">{dep.command}</code></p>}
        </>
      )}
      {cands && cands.length > 0 && !dep.found && (
        <ul className="grid gap-1 text-[13px]">
          {cands.map((c) => <li key={c} className="flex items-center gap-2"><code className="flex-1 truncate">{c}</code><Button onClick={() => run(api("deps.locate", { id, path: c }))}>Use this</Button></li>)}
        </ul>
      )}
      {open && !dep.found && (
        <form className="flex gap-2" onSubmit={(e) => { e.preventDefault(); void run(api("deps.locate", { id, path })); }}>
          <input className={inputCls} value={path} placeholder={`Full path, e.g. /opt/${id}/bin/${id}`} onChange={(e) => setPath(e.target.value)} />
          <Button type="button" onClick={() => setPick(true)}>Browse…</Button>
          <Button type="submit" kind="primary" disabled={!path.trim()}>Use</Button>
        </form>
      )}
      <FolderPicker open={pick} title={`Open the folder that contains ${id}`} onClose={() => setPick(false)} onPick={(p) => { setPick(false); setPath(p); void run(api("deps.locate", { id, path: p })); }} />
      {job && job.state !== "idle" && <p className={`text-[13px] ${job.state === "failed" ? "text-danger" : "text-muted"}`}>{job.message}</p>}
      {dep.note && (job?.state === "done" || dep.found) && <p className="text-[12px] text-muted">{dep.note}</p>}
      {msg && <p className="text-[13px] text-danger">{msg}</p>}
    </div>
  );
}
