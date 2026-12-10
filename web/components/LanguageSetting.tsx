"use client";
import { api } from "@/lib/bridge";
import { useNotify, useToast } from "@/lib/toast";
import type { AppSettings } from "@/lib/types";
import { Label, inputCls } from "./ui";

const CHOICES: { value: AppSettings["speech_languages"]; label: string }[] = [
  { value: "en,hi", label: "English and Hindi" },
  { value: "en", label: "English only" },
  { value: "hi", label: "Hindi only" },
];

/** The only languages Nova listens for. Saved, and nothing else changes it. */
export function LanguageSetting({ settings, onChange }: { settings: AppSettings; onChange: (s: AppSettings) => void }) {
  const toast = useToast(), notify = useNotify();
  const save = (key: string, value: string) => api<AppSettings>("settings.set", { key, value }).then((s) => { onChange(s); notify("Saved. Applies the next time Nova starts"); }).catch(toast);
  return (
    <section className="glass grid gap-3 rounded-card p-5">
      <h2 className="text-[16px] font-semibold">Speech language</h2>
      <p className="text-[13px] text-muted">Nova understands English and Hindi, and always answers in English. No other language is ever tried, so background noise is never mistaken for one.</p>
      <Label text="Understand">
        <select className={inputCls} value={settings.speech_languages} onChange={(e) => void save("speech_languages", e.target.value)}>
          {CHOICES.map((c) => <option key={c.value} value={c.value}>{c.label}</option>)}
        </select>
      </Label>
    </section>
  );
}
