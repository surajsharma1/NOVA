"use client";
import { useEffect, useState, type ReactNode } from "react";
import { api } from "@/lib/bridge";
import { useNotify, useToast } from "@/lib/toast";
import type { AppSettings } from "@/lib/types";
import { AnswerSettings } from "./AnswerSettings";
import { AssistantSetup } from "./AssistantSetup";
import { LanguageSetting } from "./LanguageSetting";
import { MicrophoneSetting } from "./MicrophoneSetting";
import { VoiceLock } from "./VoiceLock";
import { VoiceSetting } from "./VoiceSetting";
import { Empty } from "./ui";

function Choice({ on, title, text, onPick }: { on: boolean; title: string; text: string; onPick: () => void }) {
  return (
    <button type="button" role="radio" aria-checked={on} onClick={onPick}
      className={`cursor-pointer rounded-btn border p-3 text-left transition-colors duration-150 ${on ? "border-accent bg-accent/15" : "border-line hover:bg-white/[0.06]"}`}>
      <span className="block font-medium">{title}</span><span className="mt-0.5 block text-[12px] text-muted">{text}</span>
    </button>
  );
}

function Block({ title, children }: { title: string; children: ReactNode }) {
  return <section className="glass grid gap-3 rounded-card p-5"><h2 className="text-[16px] font-semibold">{title}</h2>{children}</section>;
}

/** Everything about the assistant in ONE place: which brain answers, the AI provider and its key, speech, voice, microphone and how call questions are answered. */
export function AssistantSettings() {
  const toast = useToast(), notify = useNotify();
  const [s, setS] = useState<AppSettings | null>(null);
  useEffect(() => { api<AppSettings>("settings.getAll").then(setS).catch(toast); }, [toast]);
  if (!s) return <Empty>Loading…</Empty>;
  const set = async (key: string, value: string | boolean) => { try { setS(await api<AppSettings>("settings.set", { key, value })); notify("Saved"); } catch (e) { toast(e); } };

  return (
    <div className="grid gap-4">
      <Block title="Brain">
        <p className="text-[12px] text-muted">Nova picks the tool for each request (send an email, run a workflow, open a note). Choose who does that thinking.</p>
        <div role="radiogroup" aria-label="Brain" className="grid gap-2 md:grid-cols-2">
          <Choice on={s.assistant_brain === "nova"} title="Nova model first (recommended)" text="The small FunctionGemma model on this computer chooses the tools, fast and offline. Your AI provider steps in for open questions and anything it can’t do." onPick={() => void set("assistant_brain", "nova")} />
          <Choice on={s.assistant_brain === "provider"} title="AI provider only" text="Every request goes to your AI provider below (for example Groq). Slower, but it handles unusual wording best." onPick={() => void set("assistant_brain", "provider")} />
        </div>
        <label className="flex cursor-pointer items-start gap-3">
          <input type="checkbox" className="mt-1" checked={s.assistant_cloud} onChange={(e) => void set("assistant_cloud", e.target.checked)} />
          <span><span className="block">Use my AI provider for questions and tasks</span>
            <span className="block text-[12px] text-muted">Only the text of what you ask is sent, never your screen or files. Off: open questions become a web search and nothing leaves this computer.</span></span>
        </label>
        <label className="flex cursor-pointer items-start gap-3">
          <input type="checkbox" className="mt-1" checked={s.listen_always} onChange={(e) => void set("listen_always", e.target.checked)} />
          <span><span className="block">Always listen for “Hey Nova”</span>
            <span className="block text-[12px] text-muted">Off: the microphone opens only from the shortcut or the tray. Applies the next time NOVA starts.</span></span>
        </label>
        <p className="text-[12px] text-muted">Mail is always read back and waits for your yes. Nova never replies to no-reply senders or mailing lists, never sends the same email twice, and stops at 5 emails to one person or 50 in total per day.</p>
      </Block>
      <AssistantSetup />
      <div className="grid items-start gap-4 lg:grid-cols-2">
        <MicrophoneSetting />
        <LanguageSetting settings={s} onChange={setS} />
        <VoiceSetting settings={s} onChange={setS} />
        <VoiceLock onChange={setS} />
      </div>
      <AnswerSettings />
    </div>
  );
}
