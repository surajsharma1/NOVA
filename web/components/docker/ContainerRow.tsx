"use client";
import type { DContainer, DStat } from "@/lib/types";
import { Button } from "../Button";
import { Tag } from "../ui";

const dot = (c: DContainer) =>
  c.health === "unhealthy" ? "bg-danger" : c.state === "running" ? "bg-ok" : c.state === "paused" ? "bg-amber-400" : c.state === "restarting" ? "bg-amber-400" : "bg-muted/50";

export type Act = "start" | "stop" | "restart" | "kill" | "pause" | "unpause" | "rm" | "logs" | "details" | "shell";

export function ContainerRow({ c, stat, busy, onAct }: { c: DContainer; stat?: DStat; busy: boolean; onAct: (a: Act, c: DContainer) => void }) {
  const running = c.state === "running", paused = c.state === "paused";
  const btn = (a: Act, label: string, kind: "ghost" | "danger" = "ghost", disabled = false) => (
    <Button kind={kind} className="!h-8 !px-2.5 !text-[12px]" disabled={busy || disabled} onClick={() => onAct(a, c)}>{label}</Button>
  );
  return (
    <div className="grid grid-cols-[minmax(0,2.2fr)_minmax(0,1.2fr)_90px_auto] items-center gap-3 border-t border-line/50 px-3 py-2 transition-colors duration-150 hover:bg-raised/40">
      <div className="flex min-w-0 items-center gap-2.5">
        <span className={`h-2.5 w-2.5 shrink-0 rounded-full ${dot(c)}`} />
        <div className="min-w-0"><div className="truncate font-medium">{c.name}</div><div className="truncate text-[12px] text-muted">{c.image}</div></div>
      </div>
      <div className="min-w-0 text-[12px]">
        <div className="truncate">{c.status}{c.health === "unhealthy" && <span className="ml-1"><Tag tone="danger">unhealthy</Tag></span>}</div>
        <div className="truncate text-muted" title={c.ports}>{c.ports || "no ports"}</div>
      </div>
      <div className="text-right font-mono text-[12px]">{running && stat ? <><div>{stat.cpu.toFixed(1)}% cpu</div><div className="text-muted">{stat.mem}</div></> : <span className="text-muted">—</span>}</div>
      <div className="flex flex-wrap justify-end gap-1.5">
        {running || paused ? btn("stop", "Stop") : btn("start", "Start")}
        {btn("restart", "Restart", "ghost", !running)}
        {paused ? btn("unpause", "Resume") : btn("pause", "Pause", "ghost", !running)}
        {btn("logs", "Logs")}{btn("details", "Details")}{btn("shell", "Shell", "ghost", !running)}
        {btn("kill", "Kill", "danger", !running && !paused)}{btn("rm", "Remove", "danger")}
      </div>
    </div>
  );
}
