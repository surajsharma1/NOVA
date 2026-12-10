"use client";
import { useCallback, useEffect, useState } from "react";
import { api } from "@/lib/bridge";
import { useNotify, useToast } from "@/lib/toast";
import type { AppSettings } from "@/lib/types";

type Voice = { id: number; name: string; accent: "American" | "British"; current: boolean };

/** Which voice Nova speaks with. Clicking a voice makes it live straight away (her next sentence uses it; nothing restarts); ▶ plays a sample without choosing it. */
export function VoiceSetting({ settings, onChange }: { settings: AppSettings; onChange: (s: AppSettings) => void }) {
  const toast = useToast(), notify = useNotify();
  const [voices, setVoices] = useState<Voice[]>([]);
  const [playing, setPlaying] = useState<number | null>(null);

  const load = useCallback(() => api<Voice[]>("voice.list").then(setVoices).catch(toast), [toast]);
  useEffect(() => { void load(); }, [load, settings.voice_speaker]);

  const preview = async (id: number) => {
    setPlaying(id);
    try { await api("voice.preview", { id }); } catch (e) { toast(e); }
    window.setTimeout(() => setPlaying((p) => (p === id ? null : p)), 4500);
  };
  const choose = async (v: Voice) => {
    if (v.current) return void preview(v.id);
    try {
      onChange(await api<AppSettings>("settings.set", { key: "voice_speaker", value: v.id }));
      notify(`Voice changed to ${v.name}. She uses it from her next sentence.`);
      void preview(v.id);
    } catch (e) { toast(e); }
  };

  return (
    <section className="glass grid gap-3 rounded-card p-5 lg:col-span-2">
      <h2 className="text-[16px] font-semibold">Nova’s voice</h2>
      <p className="text-[13px] text-muted">She always answers in English. Click a voice to switch to it right now and hear it; the ▶ plays a sample without changing anything.</p>
      <div className="grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-cols-4" role="radiogroup" aria-label="Nova's voice">
        {voices.map((v) => (
          <div key={v.id} className={`flex items-center gap-1 rounded-btn border pr-1 transition-colors duration-150 ${v.current ? "border-accent bg-accent/20" : "border-line hover:bg-white/[0.06]"}`}>
            <button role="radio" aria-checked={v.current} onClick={() => void choose(v)} className="flex-1 cursor-pointer px-3 py-2 text-left">
              <span className="block text-[14px] font-medium">{v.name}</span>
              <span className="block text-[11px] text-muted">{v.accent}{v.current ? " · in use" : ""}</span>
            </button>
            <button onClick={() => void preview(v.id)} aria-label={`Play a sample of ${v.name}`} title="Play a sample"
              className="grid h-8 w-8 cursor-pointer place-items-center rounded-full text-[12px] text-muted hover:text-ink">{playing === v.id ? "…" : "▶"}</button>
          </div>
        ))}
      </div>
    </section>
  );
}
