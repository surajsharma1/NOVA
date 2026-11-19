"use client";
import { useCallback, useEffect, useState } from "react";
import { api } from "@/lib/bridge";
import { useInterval } from "@/lib/hooks";
import { useToast } from "@/lib/toast";
import type { AudioChoice, RecState } from "@/lib/types";
import { Button } from "../Button";
import { type Dep, MissingTool } from "../MissingTool";
import { Tag } from "../ui";

export const AUDIO: [AudioChoice, string][] = [["none", "No audio"], ["mic", "Microphone"], ["system", "System sound"], ["both", "Mic + system"]];

export function AudioChips({ value, onChange }: { value: AudioChoice; onChange: (v: AudioChoice) => void }) {
  return (
    <div className="flex flex-wrap items-center gap-2">
      <span className="text-[12px] text-muted">Audio</span>
      {AUDIO.map(([v, l]) => (
        <button key={v} onClick={() => onChange(v)} className={`cursor-pointer rounded-btn border px-3 py-1 text-[13px] transition-colors duration-150 ${value === v ? "border-accent bg-accent/20" : "border-line hover:bg-raised"}`}>{l}</button>
      ))}
    </div>
  );
}

/** In-meeting recording controls: pick audio, then start/stop. KDE's share dialog picks the screen or window (once, if you
 *  ask NOVA to remember it). If this computer can't capture the screen yet, the missing pieces are offered right here. */
export function RecordingBar({ sessionId, title }: { sessionId: number; title: string }) {
  const toast = useToast();
  const [rec, setRec] = useState<RecState>({ status: "idle", recordingId: null, message: "" });
  const [audio, setAudio] = useState<AudioChoice>("none");
  const [ready, setReady] = useState<boolean | null>(null);        // can this computer capture the screen at all?
  const [remember, setRemember] = useState(true);
  const [remembered, setRemembered] = useState(false);
  const poll = useCallback(() => { api<RecState>("recording.state").then(setRec).catch(() => {}); }, []);
  const check = useCallback(() => {
    api<Dep[]>("deps.list").then((l) => setReady(!!l.find((d) => d.id === "screen-capture")?.found)).catch(() => setReady(true));
    api<{ remembered: boolean }>("recording.screenMemory").then((m) => setRemembered(m.remembered)).catch(() => {});
  }, []);
  useEffect(poll, [poll]);
  useEffect(check, [check]);
  useInterval(poll, 1000);
  const busy = ["starting", "recording", "finishing"].includes(rec.status);
  const idle = !busy;

  const start = async () => {
    setRec({ status: "starting", recordingId: null, message: remember && remembered ? "Starting with your remembered screen…" : "Waiting for screen selection…" });
    try { await api("recording.start", { mode: "screen", audio, title, sessionId, remember }); } catch (e) { toast(e); poll(); }
  };
  const forget = () => api("recording.forgetScreen").then(() => setRemembered(false)).catch(toast);

  return (
    <div className="grid gap-2 rounded-btn bg-raised/40 p-3">
      <div className="flex items-center gap-3">
        <span className="font-medium">Screen recording</span>
        {rec.status === "recording" && <Tag tone="danger">● recording</Tag>}
        {rec.status === "finishing" && <Tag>finishing…</Tag>}
        <span className="flex-1" />
        {rec.status === "recording" || rec.status === "starting"
          ? <Button kind="danger" className="!h-9" onClick={() => api("recording.stop").then(poll).catch(toast)}>Stop recording</Button>
          : <Button className="!h-9" disabled={busy || ready === false} onClick={start}>Start recording</Button>}
      </div>
      {ready === false && idle && <MissingTool id="screen-capture" compact onFixed={check} />}
      {idle && ready !== false && (
        <>
          <AudioChips value={audio} onChange={setAudio} />
          <div className="flex flex-wrap items-center gap-3 text-[13px]">
            <label className="flex cursor-pointer items-center gap-2"><input type="checkbox" checked={remember} onChange={(e) => setRemember(e.target.checked)} />Remember my screen (don’t ask next time)</label>
            {remembered && <button className="cursor-pointer text-[12px] text-muted underline" onClick={forget}>Forget the remembered screen</button>}
          </div>
        </>
      )}
      {rec.message && <p className={`text-[13px] ${rec.status === "failed" ? "text-danger" : "text-muted"}`}>{rec.message}</p>}
      {idle && !rec.message && ready !== false && <p className="text-[12px] text-muted">{remember && remembered ? "NOVA will record the screen you chose before." : "KDE will ask which screen or window to share."} Saved to your recordings folder (Settings).</p>}
    </div>
  );
}
