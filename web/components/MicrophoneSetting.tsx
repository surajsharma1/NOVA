"use client";
import { useEffect, useState } from "react";
import { api } from "@/lib/bridge";
import { useNotify, useToast } from "@/lib/toast";
import type { AppSettings } from "@/lib/types";
import { Button } from "./Button";
import { Label, Tag, inputCls } from "./ui";

type Mic = { name: string; label: string; builtin: boolean; bluetooth: boolean; clean?: boolean };
type Check = { ok: boolean; verdict: string; advice: string; peak_db: number | null; rms_db: number | null; noise_db: number | null; clipped: number; source: string };

const VERDICT: Record<string, { text: string; tone: "ok" | "danger" | "accent" | "muted" }> = {
  good: { text: "Clear", tone: "ok" }, noisy: { text: "Noisy", tone: "accent" }, too_loud: { text: "Too loud", tone: "danger" },
  too_quiet: { text: "Too quiet", tone: "danger" }, none: { text: "No sound", tone: "danger" },
};
const db = (v: number | null) => (v == null ? "–" : `${v.toFixed(0)} dB`);
// -60 dB (silence) .. 0 dB (full scale) as a bar
const bar = (v: number | null) => `${Math.max(0, Math.min(100, ((v ?? -60) + 60) / 0.6))}%`;

/** Which input "Hey Nova" listens on (default: this device's own microphone) and a recording test for any input. */
export function MicrophoneSetting() {
  const toast = useToast(), notify = useNotify();
  const [inputs, setInputs] = useState<Mic[]>([]);
  const [selected, setSelected] = useState("");
  const [testing, setTesting] = useState(false);
  const [check, setCheck] = useState<Check | null>(null);
  useEffect(() => { api<{ inputs: Mic[]; selected: string }>("mic.list").then((r) => { setInputs(r.inputs); setSelected(r.selected); }).catch(toast); }, [toast]);
  const save = (value: string) => api<AppSettings>("settings.set", { key: "mic_source", value }).then(() => { setSelected(value); setCheck(null); notify("Saved. Applies the next time Nova starts listening"); }).catch(toast);
  const test = () => { setTesting(true); setCheck(null); api<Check>("mic.test", { source: selected, seconds: 5 }).then(setCheck).catch(toast).finally(() => setTesting(false)); };
  const play = () => api("mic.play").catch(toast);
  const clean = inputs.find((i) => i.clean);
  const v = check ? VERDICT[check.verdict] ?? VERDICT.none : null;
  return (
    <section className="glass grid gap-3 rounded-card p-5">
      <h2 className="text-[16px] font-semibold">Microphone</h2>
      <p className="text-[13px] text-muted">The input Nova listens on. By default it is always this device’s own microphone, even when a Bluetooth headset is connected (a headset mic would drop its sound to call quality).</p>
      <Label text="Listen on">
        <select className={inputCls} value={selected} onChange={(e) => void save(e.target.value)}>
          <option value="">This device’s built-in microphone (default)</option>
          {inputs.filter((i) => !i.builtin).map((i) => <option key={i.name} value={i.name}>{i.clean ? "★ " : ""}{i.label}{i.clean ? " (noise-free, recommended)" : ""}{i.bluetooth ? " (Bluetooth: call-quality audio)" : ""}</option>)}
        </select>
      </Label>
      <p className="text-[12.5px] text-muted">
        {clean ? "“NOVA Clean Mic” is available to every app on this computer. Pick it as the microphone in Teams, Chrome, Zoom or OBS to send filtered, noise-free sound."
          : "No “NOVA Clean Mic” yet. It appears after you log out and back in once (its setup file is already in place)."}
      </p>
      <div className="flex flex-wrap items-center gap-3">
        <Button kind="primary" onClick={test} disabled={testing}>{testing ? "Recording… say something" : "Test microphone (5 s)"}</Button>
        {check?.ok && <Button kind="ghost" onClick={play}>Play it back</Button>}
        {v && <Tag tone={v.tone}>{v.text}</Tag>}
      </div>
      {check && (
        <div className="grid gap-2 rounded-btn border border-white/10 bg-white/[0.04] p-3 text-[13px]">
          <div className="h-2 overflow-hidden rounded-full bg-white/10" aria-label="Loudest point"><div className="h-full rounded-full bg-accent" style={{ width: bar(check.peak_db) }} /></div>
          <div className="flex flex-wrap gap-x-5 gap-y-1 text-muted"><span>Loudest {db(check.peak_db)}</span><span>Voice level {db(check.rms_db)}</span><span>Background {db(check.noise_db)}</span><span>Clipped samples {check.clipped}</span></div>
          <p>{check.advice}</p>
        </div>
      )}
    </section>
  );
}
