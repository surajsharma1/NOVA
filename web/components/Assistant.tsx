"use client";
import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "@/lib/bridge";
import { useInterval } from "@/lib/hooks";
import { useToast } from "@/lib/toast";
import type { AiJob, AnswerPrefs, ChatMsg, ListenState, ProvidersResp, TranscriptLine } from "@/lib/types";

type Ctx = { ready: boolean; provider: string; model: string; agenda: boolean; context: boolean; prepNotes: number; liveNotes: number; transcriptLines: number; listening: boolean };
import { Markdown } from "@/components/Markdown";
import { Button } from "./Button";
import { areaCls } from "./ui";

const FONT_STEP = 2, FONT_MIN = 12, FONT_MAX = 32;

/** Chat with the assistant. Fills the space it is given, so the page around it decides the size. Questions heard on the call
 *  are answered by the backend by itself; this view follows whatever answer is being written. */
export function Assistant() {
  const toast = useToast();
  const [msgs, setMsgs] = useState<ChatMsg[]>([]);
  const [text, setText] = useState("");
  const [job, setJob] = useState<number | null>(null);
  const [ready, setReady] = useState<boolean | null>(null);
  const [dict, setDict] = useState<{ id: number; status: string } | null>(null);
  const [listen, setListen] = useState<ListenState>({ listening: {}, error: "", total: 0 });
  const [useMe, setUseMe] = useState(false);
  const [lines, setLines] = useState<TranscriptLine[]>([]);
  const [ctx, setCtx] = useState<Ctx | null>(null);
  const [prefs, setPrefs] = useState<AnswerPrefs | null>(null);
  const asking = useRef(false);   // a question of ours is being sent: do not mistake its answer for one started elsewhere
  const followed = useRef<number | null>(null);   // the answer this view is showing or last showed, so it is never added twice
  const end = useRef<HTMLDivElement>(null);
  const listening = Object.values(listen.listening).some(Boolean);

  useEffect(() => {
    api<ProvidersResp>("ai.providers").then((r) => setReady(r.providers.some((p) => p.hasKey))).catch(toast);
    api<{ role: "user" | "assistant"; content: string }[]>("ai.history").then((h) => setMsgs(h.map((m) => ({ ...m })))).catch(() => {});
    api<ListenState>("ai.listen.state").then(setListen).catch(() => {});
    api<AnswerPrefs>("ai.answerPrefs.get").then(setPrefs).catch(() => {});
  }, [toast]);
  useEffect(() => { end.current?.scrollIntoView({ block: "end" }); }, [msgs]);

  // stream the answer by polling the job
  useInterval(async () => {
    if (job === null) return;
    try {
      const j = await api<AiJob>("ai.poll", { jobId: job });
      setMsgs((m) => {
        const copy = [...m];
        copy[copy.length - 1] = { role: "assistant", content: j.text || (j.status === "running" ? "…" : ""), meta: j.provider ? `${j.provider} · ${j.model}` : "",
          error: j.status === "failed" };
        if (j.status === "failed") copy[copy.length - 1].content = (j.text ? j.text + "\n\n" : "") + j.error;
        return copy;
      });
      if (j.status !== "running") setJob(null);
    } catch (e) { toast(e); setJob(null); }
  }, job === null ? null : 250);

  useInterval(() => { api<Ctx>("ai.context").then(setCtx).catch(() => {}); }, 4000);
  useEffect(() => { api<Ctx>("ai.context").then(setCtx).catch(() => {}); }, []);

  // dictation job
  useInterval(async () => {
    if (!dict) return;
    try {
      const d = await api<{ status: string; text: string; error: string }>("ai.dictate.poll", { jobId: dict.id });
      if (d.status === "done") { setText((t) => (t ? t + " " : "") + d.text); setDict(null); }
      else if (d.status === "failed") { toast(new Error(d.error)); setDict(null); }
      else setDict({ id: dict.id, status: d.status });
    } catch (e) { toast(e); setDict(null); }
  }, dict ? 400 : null);

  // live transcript + listener health
  const since = useRef(0);
  useInterval(async () => {
    try {
      const [s, t] = await Promise.all([api<ListenState>("ai.listen.state"), api<{ lines: TranscriptLine[]; total: number }>("ai.transcript", { since: since.current })]);
      setListen(s);
      if (t.lines.length) {
        since.current = t.total;
        setLines((l) => [...l, ...t.lines].slice(-60));
      }
    } catch { /* ignore transient errors */ }
  }, listening ? 1000 : null);

  // an answer NOVA started by itself (a question heard on the call): show the question and follow the answer as it is written
  useInterval(async () => {
    if (job !== null || asking.current) return;
    try {
      const current = await api<{ jobId: number; question: string } | null>("ai.current");
      if (current && !asking.current && current.jobId !== followed.current) {   // checked after the wait: our own send may have started it
        followed.current = current.jobId;
        setMsgs((m) => [...m, { role: "user", content: current.question }, { role: "assistant", content: "…" }]);
        setJob(current.jobId);
      }
    } catch { /* ignore transient errors */ }
  }, listening ? 500 : null);

  const ask = useCallback(async (q: string, transcript = false) => {
    if (!q.trim() || job !== null) return;
    asking.current = true;
    setMsgs((m) => [...m, { role: "user", content: q }, { role: "assistant", content: "…" }]);
    setText("");
    try {
      const { jobId } = await api<{ jobId: number }>("ai.send", { text: q, transcript });
      followed.current = jobId;
      setJob(jobId);
    }
    catch (e) { setMsgs((m) => [...m.slice(0, -1), { role: "assistant", content: (e as Error).message, error: true }]); }
    finally { asking.current = false; }
  }, [job]);

  const changePrefs = (patch: Partial<AnswerPrefs>) => api<AnswerPrefs>("ai.answerPrefs.set", { prefs: patch }).then(setPrefs).catch(toast);
  const fontSize = prefs?.fontSize ?? 16;

  const toggleDictation = async () => {
    try {
      if (dict) { await api("ai.dictate.stop", { jobId: dict.id }); setDict({ id: dict.id, status: "transcribing" }); }
      else setDict({ id: (await api<{ jobId: number }>("ai.dictate.start")).jobId, status: "recording" });
    } catch (e) { toast(e); }
  };
  const toggleListen = async () => {
    try {
      if (listening) { await api("ai.listen.stop"); setListen({ listening: {}, error: "", total: listen.total }); }
      else { await api("ai.listen.start", { them: true, me: useMe }); since.current = 0; setLines([]); setListen(await api<ListenState>("ai.listen.state")); }
    } catch (e) { toast(e); }
  };
  const clear = async () => { await api("ai.clear").catch(toast); setMsgs([]); };

  if (ready === false) {
    return <div className="glass rounded-card p-5"><h2 className="font-semibold">Set up your AI assistant</h2>
      <p className="mt-2 text-[13px] text-muted">Add a free API key (OpenRouter, Gemini, Groq…) to start. <Link href="/assistant/" className="text-accent underline">Open setup</Link></p></div>;
  }

  return (
    <div className="flex h-full min-h-0 flex-col gap-3">
      {ctx?.ready && (
        <p className="text-[12px] text-muted">Using <b className="text-ink">{ctx.provider}</b> · {ctx.model}. It sees: {[ctx.agenda && "agenda", ctx.context && "background",
          ctx.prepNotes > 0 && `${ctx.prepNotes} prep note${ctx.prepNotes > 1 ? "s" : ""}`, ctx.liveNotes > 0 && `${ctx.liveNotes} live note${ctx.liveNotes > 1 ? "s" : ""}`,
          ctx.transcriptLines > 0 && `${ctx.transcriptLines} lines of the call`].filter(Boolean).join(", ") || "only your question"}.</p>
      )}
      <div className="glass min-h-[160px] flex-1 overflow-y-auto rounded-card p-4" style={{ fontSize }}>
        {msgs.length === 0 && <p className="text-muted">Ask anything, or turn on <b>Listen</b>: questions from the call are answered automatically.</p>}
        {msgs.map((m, i) => (
          <div key={i} className={`mb-3 flex ${m.role === "user" ? "justify-end" : ""}`}>
            <div className={`max-w-[88%] rounded-card px-3.5 py-2.5 ${m.role === "user" ? "bg-accent/25" : m.error ? "bg-danger/15 text-danger" : "bg-raised/70"}`}>
              {m.role === "assistant" && !m.error ? <Markdown text={m.content} className="!text-[1em] !leading-relaxed" /> : <span className="whitespace-pre-wrap">{m.content}</span>}
              {m.meta && <div className="mt-1 text-[11px] text-muted/70">{m.meta}</div>}
            </div>
          </div>
        ))}
        <div ref={end} />
      </div>

      {listening && lines.length > 0 && (
        <div className="glass max-h-24 overflow-y-auto rounded-btn p-2 text-[12px]">
          {lines.slice(-6).map((l, i) => <div key={i} className={l.question ? "rounded bg-amber-400/10 px-1" : ""}><b className={l.speaker === "Them" ? "text-amber-400" : "text-ok"}>{l.speaker}:</b> {l.text}{l.question && <span className="ml-1.5 text-[10px] font-semibold uppercase text-amber-400">question</span>}</div>)}
        </div>
      )}
      {listen.error && <p className="text-[12px] text-danger">{listen.error}</p>}
      {listening && (
        <div className="flex items-center gap-3 text-[12px] text-muted" aria-live="polite">
          <span className="flex h-3 w-24 items-center gap-0.5" aria-hidden>
            {[0.02, 0.05, 0.1, 0.18, 0.3].map((t, i) => <span key={i} className={`h-full flex-1 rounded-sm transition-colors ${(listen.level ?? 0) >= t ? "bg-ok" : "bg-white/15"}`} />)}
          </span>
          <span>{listen.heardAgo == null ? "Listening to your computer's sound — nothing heard yet. Play or join the call." : listen.speaking ? "Someone is speaking…" : listen.heardAgo < 8 ? "Hearing the call." : `Last heard ${Math.round(listen.heardAgo)} s ago.`}</span>
          <span className="ml-auto text-[11px] text-muted/70" title={listen.vad === "silero" ? "Only speech is transcribed; background noise is ignored." : "Basic noise filter. Run tools/fetch_vad_model.py for the stronger speech detector."}>noise filter: {listen.vad === "silero" ? "smart" : "basic"}</span>
        </div>
      )}

      <div className="flex flex-wrap items-center gap-2">
        <Button onClick={toggleListen} className={listening ? "!border-danger !text-danger" : ""}>{listening ? "● Listening — stop" : "Listen to the call"}</Button>
        <label className="flex cursor-pointer items-center gap-1.5 text-[12px] text-muted"><input type="checkbox" checked={useMe} disabled={listening} onChange={(e) => setUseMe(e.target.checked)} />also my mic</label>
        <label className="flex cursor-pointer items-center gap-1.5 text-[12px] text-muted" title="When the other person asks a question, NOVA answers it by itself (speed and length: Settings → Answers).">
          <input type="checkbox" checked={prefs?.auto ?? true} onChange={(e) => void changePrefs({ auto: e.target.checked })} />answer questions automatically</label>
        <span className="flex items-center gap-1" role="group" aria-label="Answer text size">
          <Button className="!h-8 !px-3 !text-[12px]" disabled={fontSize <= FONT_MIN} aria-label="Smaller text" onClick={() => void changePrefs({ fontSize: fontSize - FONT_STEP })}>A−</Button>
          <Button className="!h-8 !px-3 !text-[14px]" disabled={fontSize >= FONT_MAX} aria-label="Larger text" onClick={() => void changePrefs({ fontSize: fontSize + FONT_STEP })}>A+</Button>
        </span>
        <Button className="ml-auto" onClick={clear}>Clear</Button>
      </div>
      <div className="flex items-end gap-2">
        <textarea className={`${areaCls} !h-[52px]`} rows={2} value={text} placeholder="Type a question…  (Enter to send, Shift+Enter for a new line)"
          onChange={(e) => setText(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); void ask(text, listening); } }} />
        <Button onClick={toggleDictation} className={dict?.status === "recording" ? "!border-danger !text-danger" : ""} title="Dictate with your microphone">
          {!dict ? "🎤" : dict.status === "recording" ? "■ Stop" : "…"}
        </Button>
        {job !== null ? <Button kind="danger" onClick={() => api("ai.stop", { jobId: job }).catch(toast)}>Stop</Button>
          : <Button kind="primary" disabled={!text.trim()} onClick={() => ask(text, listening)}>Send</Button>}
      </div>
      <p className="text-[11px] text-muted/70">Your questions, meeting context{listening ? " and the call audio" : ""} are sent to the provider you chose. NOVA’s windows are hidden from screen sharing.</p>
    </div>
  );
}
