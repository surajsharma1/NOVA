"use client";
import { useState } from "react";
import { api } from "@/lib/bridge";
import { useToast } from "@/lib/toast";
import type { ModelList, ProviderInfo } from "@/lib/types";
import { Button } from "./Button";
import { Empty, Tag, inputCls } from "./ui";

/** Accepts the current response shape and, defensively, an older engine's plain list of names. */
function normalize(r: unknown): ModelList {
  const raw = Array.isArray(r) ? r : (r as { models?: unknown })?.models;
  const models = (Array.isArray(raw) ? raw : []).map((m) => (typeof m === "string" ? { id: m, free: false } : { id: String((m as { id?: unknown })?.id ?? ""), free: Boolean((m as { free?: unknown })?.free) })).filter((m) => m.id);
  const o = (!Array.isArray(r) && r && typeof r === "object" ? r : {}) as Partial<ModelList>;
  return { models, auto: o.auto ?? "", override: o.override ?? "", effective: o.effective ?? "" };
}

/** Shows the model NOVA chose automatically, lets you see every model the key can use, and pick another (or go back to Auto). */
export function ModelPicker({ p, onChange }: { p: ProviderInfo; onChange: (model: string) => void }) {
  const toast = useToast();
  const [open, setOpen] = useState(false);
  const [list, setList] = useState<ModelList | null>(null);
  const [q, setQ] = useState("");
  const [freeOnly, setFreeOnly] = useState(p.id === "openrouter");
  const [busy, setBusy] = useState(false);

  const load = async (refresh = false) => {
    setBusy(true);
    try { setList(normalize(await api<unknown>("ai.models", { provider: p.id, refresh }))); } catch (e) { toast(e); } finally { setBusy(false); }
  };
  const toggle = () => { setOpen(!open); if (!open && !list) void load(); };
  const hasFree = !!list?.models.some((m) => m.free);
  const shown = (list?.models ?? []).filter((m) => (!freeOnly || !hasFree || m.free) && m.id.toLowerCase().includes(q.toLowerCase()));
  const using = p.override || p.auto;

  return (
    <div className="mt-2">
      <div className="flex flex-wrap items-center gap-2 text-[13px]">
        <span className="text-muted">Model:</span>
        {using ? <b className="break-all">{using}</b> : <span className="text-muted">will be chosen automatically on first use</span>}
        <Tag tone={p.override ? "accent" : "ok"}>{p.override ? "your choice" : "auto"}</Tag>
        <span className="flex-1" />
        <Button className="!h-8 !px-3" onClick={toggle}>{open ? "Hide models" : `See ${p.modelCount ? p.modelCount + " " : ""}models`}</Button>
      </div>
      {open && (
        <div className="mt-2 rounded-btn border border-line/70 bg-bg/40 p-3">
          <div className="flex flex-wrap items-center gap-2">
            <input className={`${inputCls} !h-9 max-w-64`} placeholder="Search models…" value={q} onChange={(e) => setQ(e.target.value)} />
            {hasFree && <label className="flex cursor-pointer items-center gap-1.5 text-[12px] text-muted"><input type="checkbox" checked={freeOnly} onChange={(e) => setFreeOnly(e.target.checked)} />free only</label>}
            <span className="flex-1" />
            <Button className="!h-8 !px-3" disabled={busy} onClick={() => load(true)}>{busy ? "Loading…" : "Refresh list"}</Button>
          </div>
          <div className="mt-2 max-h-56 overflow-y-auto">
            <button onClick={() => onChange("")} className={`flex w-full cursor-pointer items-center gap-2 rounded px-2 py-1.5 text-left text-[13px] hover:bg-raised/60 ${!p.override ? "bg-accent/15" : ""}`}>
              <b>Auto (recommended)</b><span className="text-muted">— NOVA picks, and switches if a model disappears</span></button>
            {shown.map((m) => (
              <button key={m.id} onClick={() => onChange(m.id)} className={`flex w-full cursor-pointer items-center gap-2 rounded px-2 py-1 text-left text-[13px] hover:bg-raised/60 ${p.override === m.id ? "bg-accent/15" : ""}`}>
                <span className="min-w-0 flex-1 break-all">{m.id}</span>{m.free && <Tag tone="ok">free</Tag>}{m.id === list?.auto && <Tag>auto pick</Tag>}
              </button>
            ))}
            {list && shown.length === 0 && <Empty className="!min-h-[10vh] !py-3">No models match.</Empty>}
          </div>
        </div>
      )}
    </div>
  );
}
