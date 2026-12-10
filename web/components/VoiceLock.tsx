"use client";
import { useEffect, useState } from "react";
import { api } from "@/lib/bridge";
import { useNotify, useToast } from "@/lib/toast";
import type { AppSettings } from "@/lib/types";
import { Button } from "./Button";
import { Tag } from "./ui";

type Status = { enrolled: boolean; model: boolean; on: boolean; sentences: string[] };

/** Teach Nova the owner's voice, then answer to nobody else. */
export function VoiceLock({ onChange }: { onChange: (s: AppSettings) => void }) {
  const toast = useToast(), notify = useNotify();
  const [st, setSt] = useState<Status | null>(null);
  const [recording, setRecording] = useState(false);
  useEffect(() => { api<Status>("voice.status").then(setSt).catch(toast); }, [toast]);
  const enrol = () => { setRecording(true); api<Status>("voice.enrol").then((r) => { setSt(r); notify("Voice saved. Turn on “Only my voice”"); }).catch(toast).finally(() => setRecording(false)); };
  const toggle = (on: boolean) => api<AppSettings>("settings.set", { key: "owner_voice_only", value: on }).then((s) => { onChange(s); setSt((x) => x && { ...x, on }); notify("Saved. Applies the next time Nova starts listening"); }).catch(toast);
  const forget = () => api<Status>("voice.forget").then((r) => { setSt(r); notify("Voice removed. Nova answers everyone"); }).catch(toast);
  if (!st) return null;
  return (
    <section className="glass grid gap-3 rounded-card p-5">
      <h2 className="text-[16px] font-semibold">Voice</h2>
      <p className="text-[13px] text-muted">Nova can answer only to you. Record six sentences once; after that every spoken request is checked against your voice and anyone else is ignored.</p>
      {!st.model && <p className="text-[12.5px] text-muted">The voice model is missing. Run <code>python tools/fetch_speaker_model.py</code> once.</p>}
      {recording && <ol className="grid gap-1 text-[13px]">{st.sentences.map((s, i) => <li key={s}>{i + 1}. “{s}”</li>)}</ol>}
      <div className="flex flex-wrap items-center gap-3">
        <Button kind="primary" onClick={enrol} disabled={recording || !st.model}>{recording ? "Recording… read the six sentences (6 s each)" : st.enrolled ? "Record my voice again" : "Record my voice"}</Button>
        {st.enrolled && <Button kind="ghost" onClick={forget} disabled={recording}>Remove my voice</Button>}
        <Tag tone={st.enrolled ? "ok" : "muted"}>{st.enrolled ? "Voice saved" : "Not recorded"}</Tag>
      </div>
      <label className="flex cursor-pointer items-center gap-3">
        <input type="checkbox" checked={st.on} disabled={!st.enrolled || recording} onChange={(e) => void toggle(e.target.checked)} />
        <span>Only my voice</span>
      </label>
    </section>
  );
}
