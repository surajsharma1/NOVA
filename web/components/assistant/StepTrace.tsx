"use client";
import { useState } from "react";
import type { NovaStep } from "@/lib/types";

const MARK: Record<NovaStep["status"], { icon: string; cls: string }> = {
  running: { icon: "◌", cls: "animate-pulse text-accent" }, ok: { icon: "✓", cls: "text-ok" }, failed: { icon: "✕", cls: "text-danger" }, waiting: { icon: "●", cls: "text-accent" },
};
const seconds = (ms: number) => (ms >= 950 ? `${(ms / 1000).toFixed(1)}s` : `${ms}ms`);
const preview = (s: NovaStep) => Object.entries(s.args).map(([k, v]) => `${k}: ${v}`).join("  ·  ");

function Row({ step }: { step: NovaStep }) {
  const [open, setOpen] = useState(false);
  const m = MARK[step.status];
  const detail = step.kind === "tool" && (Object.keys(step.args).length > 0 || step.text);
  return (
    <li className="min-w-0">
      <button type="button" disabled={!detail} aria-expanded={detail ? open : undefined} onClick={() => setOpen(!open)}
        className={`flex w-full min-w-0 items-baseline gap-2 rounded px-1 py-0.5 text-left text-[12.5px] ${detail ? "cursor-pointer hover:bg-white/[0.05]" : "cursor-default"}`}>
        <span className={`w-3 shrink-0 text-center ${m.cls}`} aria-label={step.status}>{m.icon}</span>
        {step.kind === "think"
          ? <span className="truncate italic text-muted">{step.label}</span>
          : <><span className={`shrink-0 font-medium ${step.kind === "approval" ? "text-accent" : ""}`}>{step.label}</span>
            <span className="min-w-0 flex-1 truncate font-mono text-[11.5px] text-muted">{step.kind === "approval" ? step.text : preview(step)}</span></>}
        {step.ms > 0 && <span className="shrink-0 text-[11px] text-muted/70">{seconds(step.ms)}</span>}
        {detail && <span className="shrink-0 text-[10px] text-muted" aria-hidden>{open ? "▾" : "▸"}</span>}
      </button>
      {open && (
        <div className="ml-5 mt-1 mb-1.5 grid gap-1.5 rounded-btn border border-line bg-black/30 p-2 font-mono text-[11.5px]">
          {Object.keys(step.args).length > 0 && (
            <div><div className="mb-0.5 text-[10.5px] uppercase tracking-wide text-muted/70">Input</div>
              {Object.entries(step.args).map(([k, v]) => <div key={k} className="whitespace-pre-wrap break-words"><span className="text-accent">{k}</span> = {v}</div>)}</div>)}
          {step.text && <div><div className="mb-0.5 text-[10.5px] uppercase tracking-wide text-muted/70">{step.status === "failed" ? "Error" : "Result"}</div>
            <div className={`whitespace-pre-wrap break-words ${step.status === "failed" ? "text-danger" : ""}`}>{step.text}</div></div>}
        </div>
      )}
    </li>
  );
}

/** What Nova did to answer, like the tool calls in Claude Code: a one-line summary that opens into each step, and each step into its input and result. */
export function StepTrace({ steps, live = false }: { steps: NovaStep[]; live?: boolean }) {
  const [open, setOpen] = useState(live);
  const shown = steps.filter((s) => s.kind !== "think" || live || open);
  const tools = steps.filter((s) => s.kind === "tool");
  if (steps.length === 0) return null;
  const failed = tools.filter((s) => s.status === "failed").length;
  const total = tools.reduce((n, s) => n + s.ms, 0);
  const summary = live ? "Working…" : tools.length === 0 ? "Waiting for your yes" : `Ran ${tools.length} ${tools.length === 1 ? "step" : "steps"}${failed ? `, ${failed} failed` : ""}${total ? ` · ${seconds(total)}` : ""}`;
  return (
    <div className="mb-2 w-full max-w-[88%] rounded-card border border-line bg-black/20 px-2 py-1.5" role="group" aria-label="What Nova did">
      <button type="button" aria-expanded={open} onClick={() => setOpen(!open)} className="flex w-full cursor-pointer items-center gap-2 text-left text-[12.5px] text-muted hover:text-ink">
        <span aria-hidden className="w-3 text-center text-[10px]">{open ? "▾" : "▸"}</span><span>{summary}</span>
      </button>
      {open && <ul className="mt-1 grid gap-0.5">{shown.map((s) => <Row key={s.id} step={s} />)}</ul>}
    </div>
  );
}
