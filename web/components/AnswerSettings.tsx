"use client";
import { useEffect, useState } from "react";
import { api } from "@/lib/bridge";
import { useNotify, useToast } from "@/lib/toast";
import type { AnswerPrefs } from "@/lib/types";
import { Range } from "./Range";

const SPEEDS: [AnswerPrefs["speed"], string, string][] = [
  ["instant", "Instant", "as soon as the question is transcribed"],
  ["fast", "Fast", "after a 0.6 s pause"],
  ["normal", "Careful", "after a 1.5 s pause, for questions that come in pieces"],
];
const LENGTHS: [AnswerPrefs["length"], string, string][] = [
  ["brief", "Brief", "the question and a 2–3 sentence answer you can say aloud"],
  ["detailed", "Detailed", "adds what the question means and a fuller answer"],
];

function Choice<T extends string>({ value, options, onPick }: { value: T; options: [T, string, string][]; onPick: (v: T) => void }) {
  return (
    <div className="grid gap-1.5">
      <div className="flex flex-wrap gap-1.5">
        {options.map(([v, label]) => (
          <button key={v} aria-pressed={value === v} onClick={() => onPick(v)}
            className={`cursor-pointer rounded-full border px-3 py-1 text-[12px] transition-colors duration-150 ${value === v ? "border-accent bg-accent/25" : "border-white/15 bg-white/[0.06] hover:bg-white/[0.12]"}`}>{label}</button>
        ))}
      </div>
      <p className="text-[12px] text-muted">{options.find(([v]) => v === value)?.[2]}</p>
    </div>
  );
}

/** How the assistant answers questions heard on a call: whether it answers by itself, how fast, how long, and how big the text is. */
export function AnswerSettings() {
  const toast = useToast(), notify = useNotify();
  const [prefs, setPrefs] = useState<AnswerPrefs | null>(null);
  useEffect(() => { api<AnswerPrefs>("ai.answerPrefs.get").then(setPrefs).catch(toast); }, [toast]);
  if (!prefs) return null;
  const change = (patch: Partial<AnswerPrefs>) => api<AnswerPrefs>("ai.answerPrefs.set", { prefs: patch }).then((p) => { setPrefs(p); notify("Saved"); }).catch(toast);

  return (
    <section id="answers" className="glass grid gap-4 rounded-card p-5 lg:col-span-2">
      <h2 className="text-[16px] font-semibold">Answers</h2>
      <label className="flex cursor-pointer items-start gap-3">
        <input type="checkbox" className="mt-1" checked={prefs.auto} onChange={(e) => void change({ auto: e.target.checked })} />
        <span><span className="block">Answer questions automatically while listening</span>
          <span className="block text-[12px] text-muted">When the other person asks a question on the call, NOVA answers it without any button. Everything appears in the Assistant, the Meeting page and the floating pill.</span></span>
      </label>
      <div className="grid gap-4 md:grid-cols-2">
        <div><div className="mb-1.5 text-[12px] text-muted">Answer speed</div><Choice value={prefs.speed} options={SPEEDS} onPick={(speed) => void change({ speed })} /></div>
        <div><div className="mb-1.5 text-[12px] text-muted">Answer length</div><Choice value={prefs.length} options={LENGTHS} onPick={(length) => void change({ length })} /></div>
      </div>
      <div>
        <div className="mb-1.5 text-[12px] text-muted">Text size: {prefs.fontSize}</div>
        <Range min={12} max={32} step={2} value={prefs.fontSize} onChange={(e) => void change({ fontSize: Number(e.target.value) })} className="w-full max-w-sm" />
        <p className="mt-2 rounded-btn bg-black/20 p-3" style={{ fontSize: prefs.fontSize }}>Question: Tell me about yourself.<br />Answer: I’m a software engineer with five years of experience building reliable web products.</p>
      </div>
    </section>
  );
}
