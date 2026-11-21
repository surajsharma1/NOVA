"use client";
import { useEffect, useState } from "react";
import { api } from "@/lib/bridge";
import { useNotify, useToast } from "@/lib/toast";
import type { AppSettings } from "@/lib/types";
import { Label, inputCls } from "./ui";

type Mic = { name: string; label: string; builtin: boolean; bluetooth: boolean };

/** Which input "Hey Nova" listens on. Default: this device's own microphone. */
export function MicrophoneSetting() {
  const toast = useToast(), notify = useNotify();
  const [inputs, setInputs] = useState<Mic[]>([]);
  const [selected, setSelected] = useState("");
  useEffect(() => { api<{ inputs: Mic[]; selected: string }>("mic.list").then((r) => { setInputs(r.inputs); setSelected(r.selected); }).catch(toast); }, [toast]);
  const save = (value: string) => api<AppSettings>("settings.set", { key: "mic_source", value }).then(() => { setSelected(value); notify("Saved. Applies the next time Nova starts listening"); }).catch(toast);
  return (
    <section className="glass grid gap-3 rounded-card p-5">
      <h2 className="text-[16px] font-semibold">Microphone</h2>
      <p className="text-[13px] text-muted">The input Nova listens on. By default it is always this device’s own microphone, even when a Bluetooth headset is connected (a headset mic would drop its sound to call quality).</p>
      <Label text="Listen on">
        <select className={inputCls} value={selected} onChange={(e) => void save(e.target.value)}>
          <option value="">This device’s built-in microphone (default)</option>
          {inputs.filter((i) => !i.builtin).map((i) => <option key={i.name} value={i.name}>{i.label}{i.bluetooth ? " (Bluetooth: call-quality audio)" : ""}</option>)}
        </select>
      </Label>
    </section>
  );
}
