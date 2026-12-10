"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import { Markdown } from "@/components/Markdown";
import { Button } from "@/components/Button";
import { areaCls, chip } from "@/components/ui";
import { api } from "@/lib/bridge";
import { useInterval } from "@/lib/hooks";
import { useToast } from "@/lib/toast";
import type { NovaMessage, NovaPoll, NovaState, NovaStep } from "@/lib/types";
import { DraftCard } from "./DraftCard";
import { SECTIONS } from "./sections";
import { StepTrace } from "./StepTrace";

const POLL_MS = 250;

/** Chat with Nova: the same brain as the voice assistant, so everything it can do by voice it can do here by typing (or dictating). */
export function NovaChat() {
  const toast = useToast();
  const [msgs, setMsgs] = useState<NovaMessage[]>([]);
  const [text, setText] = useState("");
  const [job, setJob] = useState<number | null>(null);
  const [confirm, setConfirm] = useState(false);
  const [live, setLive] = useState<NovaStep[]>([]);
  const [dict, setDict] = useState<{ id: number; status: string } | null>(null);
  const [open, setOpen] = useState<string | null>(null);
  const end = useRef<HTMLDivElement>(null);

  useEffect(() => {
    api<NovaMessage[]>("assistant.history").then(setMsgs).catch(() => {});
    api<NovaState>("assistant.state").then((s) => setConfirm(s.confirm)).catch(() => {});
  }, []);
  useEffect(() => { end.current?.scrollIntoView({ block: "end" }); }, [msgs, confirm, live]);

  useInterval(async () => {
    if (job === null) return;
    try {
      const r = await api<NovaPoll>("assistant.poll", { jobId: job });
      if (r.status === "running") { setLive(r.steps ?? []); return; }
      setJob(null); setLive([]);
      setConfirm(!!r.confirm);
      const done = r.status === "done";
      setMsgs((m) => [...m, { role: "assistant", text: done ? (r.say ?? "") : "That request was lost. Please try again.", ok: done && !!r.ok, steps: r.steps, draft: r.draft }]);
    } catch (e) { setJob(null); toast(e); }
  }, job === null ? null : POLL_MS);

  useInterval(async () => {
    if (!dict) return;
    try {
      const d = await api<{ status: string; text: string; error: string }>("ai.dictate.poll", { jobId: dict.id });
      if (d.status === "done") { setText((t) => (t ? t + " " : "") + d.text); setDict(null); }
      else if (d.status === "failed") { toast(new Error(d.error)); setDict(null); }
      else setDict({ id: dict.id, status: d.status });
    } catch (e) { toast(e); setDict(null); }
  }, dict ? 400 : null);

  const send = useCallback(async (q: string) => {
    const t = q.trim();
    if (!t || job !== null) return;
    setMsgs((m) => [...m, { role: "user", text: t, ok: true }]);
    setText(""); setConfirm(false); setLive([]);
    try { setJob((await api<{ jobId: number }>("assistant.send", { text: t })).jobId); }
    catch (e) { setMsgs((m) => [...m, { role: "assistant", text: (e as Error).message, ok: false }]); }
  }, [job]);

  const toggleDictation = async () => {
    try {
      if (dict) { await api("ai.dictate.stop", { jobId: dict.id }); setDict({ id: dict.id, status: "transcribing" }); }
      else setDict({ id: (await api<{ jobId: number }>("ai.dictate.start")).jobId, status: "recording" });
    } catch (e) { toast(e); }
  };
  const clear = () => api("assistant.clear").then(() => { setMsgs([]); setConfirm(false); }).catch(toast);
  const section = SECTIONS.find((s) => s.id === open);
  const last = msgs.length - 1;
  /** Never sends a spoken "yes" to the AI after the question expired: ask the engine whether it is still waiting first. */
  const answerYes = async () => {
    try { if ((await api<NovaState>("assistant.state")).confirm) void send("yes"); else { setConfirm(false); toast(new Error("That request expired. Ask me again.")); } } catch (e) { toast(e); }
  };
  const discard = () => api<{ say: string }>("assistant.cancel")
    .then((r) => { setConfirm(false); setMsgs((m) => [...m.map((x) => ({ ...x, draft: null })), { role: "assistant", text: r.say, ok: true }]); }).catch(toast);
  const savedDraft = (say: string) => { setConfirm(false); setMsgs((m) => [...m.map((x) => ({ ...x, draft: null })), { role: "assistant", text: say, ok: true }]); };

  return (
    <div className="flex h-full min-h-0 flex-col gap-3">
      <div className="glass flex min-h-[160px] flex-1 flex-col overflow-y-auto rounded-card p-4" aria-live="polite">
        {msgs.length === 0 ? (
          <div className="m-auto grid w-full max-w-3xl gap-4 py-2">
            <div className="text-center">
              <h2 className="text-[20px] font-semibold">What can I do for you?</h2>
              <p className="mt-1 text-[13px] text-muted">I work across all of NOVA. Type, dictate, or just say “Hey Nova”. I ask before I send, delete or stop anything.</p>
            </div>
            <div className="grid grid-cols-2 gap-2 sm:grid-cols-5">
              {SECTIONS.map((s) => (
                <button key={s.id} onClick={() => setOpen(open === s.id ? null : s.id)} title={s.hint} aria-pressed={open === s.id}
                  className={`${chip(open === s.id)} !rounded-btn !py-2`}>{s.label}</button>
              ))}
            </div>
            {section && (
              <div className="grid gap-1.5" role="list" aria-label={`${section.label} examples`}>
                <p className="text-[12px] text-muted">{section.hint}. Click to try:</p>
                {section.examples.map((ex) => (
                  <button key={ex} role="listitem" onClick={() => void send(ex)} className="cursor-pointer rounded-btn border border-line px-3 py-2 text-left text-[13px] hover:bg-white/[0.06]">{ex}</button>
                ))}
              </div>
            )}
          </div>
        ) : msgs.map((m, i) => (
          <div key={i} className="mb-3">
            {m.role === "assistant" && m.steps && m.steps.length > 0 && <StepTrace steps={m.steps} />}
            <div className={`flex ${m.role === "user" ? "justify-end" : ""}`}>
              <div className={`max-w-[88%] rounded-card px-3.5 py-2.5 ${m.role === "user" ? "bg-accent/25" : m.ok ? "bg-raised/70" : "bg-danger/15 text-danger"}`}>
                {m.role === "assistant" && m.ok ? <Markdown text={m.text} className="!text-[1em] !leading-relaxed" /> : <span className="whitespace-pre-wrap">{m.text}</span>}
              </div>
            </div>
            {i === last && m.draft && confirm && job === null && (
              <div className="mt-2"><DraftCard key={`${m.at ?? i}-${m.text}`} draft={m.draft} busy={job !== null} onSend={() => void send("yes")} onDiscard={() => void discard()} onSaved={savedDraft} /></div>
            )}
          </div>
        ))}
        {job !== null && (live.length > 0 ? <StepTrace steps={live} live /> : <div className="mb-3 text-[13px] text-muted" role="status"><span className="animate-pulse">Nova is working…</span></div>)}
        {confirm && job === null && !msgs[last]?.draft && (
          <div className="mb-3 flex items-center gap-2" role="group" aria-label="Confirm">
            <Button kind="primary" onClick={() => void answerYes()}>Yes, go ahead</Button>
            <Button onClick={() => void discard()}>No, cancel</Button>
          </div>
        )}
        <div ref={end} />
      </div>

      {msgs.length > 0 && (
        <div className="flex flex-wrap gap-1.5" aria-label="Quick actions">
          {SECTIONS.map((s) => <button key={s.id} onClick={() => void send(s.examples[0])} disabled={job !== null} title={s.hint}
            className="cursor-pointer rounded-full border border-line px-3 py-1 text-[12px] text-muted hover:text-ink disabled:cursor-default disabled:opacity-50">{s.label}</button>)}
          <Button className="ml-auto !h-8 !px-3 !text-[12px]" onClick={clear}>Clear</Button>
        </div>
      )}

      <div className="flex items-end gap-2">
        <textarea className={`${areaCls} !h-[52px]`} rows={2} value={text} placeholder="Ask Nova or give her a task…  (Enter to send, Shift+Enter for a new line)"
          aria-label="Message to Nova" onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); void send(text); } }} />
        <Button onClick={toggleDictation} className={dict?.status === "recording" ? "!border-danger !text-danger" : ""} title="Dictate with your microphone" aria-label="Dictate">
          {!dict ? "🎤" : dict.status === "recording" ? "■ Stop" : "…"}
        </Button>
        <Button kind="primary" disabled={!text.trim() || job !== null} onClick={() => void send(text)}>Send</Button>
      </div>
      <p className="text-[11px] text-muted/70">Runs on this computer where it can; open questions go to the AI provider you chose in Settings. Nothing leaves NOVA without you seeing it.</p>
    </div>
  );
}
