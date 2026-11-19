"use client";
import { useState } from "react";
import { api } from "@/lib/bridge";
import { useNotify, useToast } from "@/lib/toast";
import type { AppSettings } from "@/lib/types";
import { Button } from "./Button";
import { FolderPicker } from "./FolderPicker";

/** Where screen recordings and meeting notes are saved. */
export function RecordingsFolder({ settings, onChange }: { settings: AppSettings; onChange: (s: AppSettings) => void }) {
  const toast = useToast(), notify = useNotify();
  const [pick, setPick] = useState(false);
  const save = (value: string) => api<AppSettings>("settings.set", { key: "recordings_dir", value }).then((s) => { onChange(s); notify("Saved"); }).catch(toast);
  return (
    <section id="recordings" className="glass grid gap-3 rounded-card p-5">
      <h2 className="text-[16px] font-semibold">Recordings folder</h2>
      <p className="text-[13px] text-muted">Screen recordings and the notes of finished meetings are saved here. The folder is created if it doesn’t exist; recordings already made stay where they are.</p>
      <div className="min-w-0 truncate rounded-btn border border-white/15 bg-white/[0.06] px-3 py-2 select-all" title={settings.recordings_dir}>{settings.recordings_dir}</div>
      <div className="flex flex-wrap items-center gap-2">
        <Button kind="primary" onClick={() => setPick(true)}>Choose folder…</Button>
        {settings.recordings_dir_custom && <Button onClick={() => void save("")}>Use the default (~/Videos/Meeting)</Button>}
        <Button onClick={() => api("export.openFolder").catch(toast)}>Open folder</Button>
      </div>
      <FolderPicker open={pick} title="Choose where recordings are saved" onClose={() => setPick(false)} onPick={(p) => { setPick(false); void save(p); }} />
    </section>
  );
}
