"use client";
import { useCallback, useEffect, useState } from "react";
import { api } from "@/lib/bridge";
import { useInterval } from "@/lib/hooks";
import { useToast } from "@/lib/toast";
import type { AudioChoice, RecState } from "@/lib/types";
import { Button } from "../Button";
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

/** In-meeting recording controls: pick audio, then start/stop. KDE's share dialog picks screen or window. */
export function RecordingBar({ sessionId, title }: { sessionId: number; title: string }) {
  const toast = useToast();
  const [rec, setRec] = useState<RecState>({ status: "idle", recordingId: null, message: "" });
  const [audio, setAudio] = useState<AudioChoice>("none");
  const poll = useCallback(() => { api<RecState>("recording.state").then(setRec).catch(() => {}); }, []);
  useEffect(poll, [poll]);
  useInterval(poll, 1000);
  const busy = ["starting", "recording", "finishing"].includes(rec.status);

  const start = async () => {
    setRec({ status: "starting", recordingId: null, message: "Waiting for screen selection…" });
    try { await api("recording.start", { mode: "screen", audio, title, sessionId }); } catch (e) { toast(e); poll(); }
  };

  return (
    <div className="grid gap-2 rounded-btn bg-raised/40 p-3">
      <div className="flex items-center gap-3">
        <span className="font-medium">Screen recording</span>
        {rec.status === "recording" && <Tag tone="danger">● recording</Tag>}
        {rec.status === "finishing" && <Tag>finishing…</Tag>}
        <span className="flex-1" />
        {rec.status === "recording" || rec.status === "starting"
          ? <Button kind="danger" className="!h-9" onClick={() => api("recording.stop").then(poll).catch(toast)}>Stop recording</Button>
          : <Button className="!h-9" disabled={busy} onClick={start}>Start recording</Button>}
      </div>
      {!busy && <AudioChips value={audio} onChange={setAudio} />}
      {rec.message && <p className={`text-[13px] ${rec.status === "failed" ? "text-danger" : "text-muted"}`}>{rec.message}</p>}
      {!busy && !rec.message && <p className="text-[12px] text-muted">KDE will ask which screen or window to share. Saved to ~/Videos/Meeting automatically.</p>}
    </div>
  );
}
