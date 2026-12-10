// The Assistant page: Nova chat (assistant.*) and the call helper / settings (ai.*), answered by a scripted brain and streamed through polling.
import type { AnswerPrefs, ListenState, NovaDraft, NovaMessage, NovaPoll, NovaStep, ProviderInfo, ProvidersResp } from "@/lib/types";
import { fail, get, put, type Handlers } from "../../store";
import { respond, type Reply } from "./assistantBrain";
import { callAnswer, scriptLines } from "./callHelper";

type NovaJob = { startedAt: number; reply: Reply; saved: boolean };
type AiJob = { startedAt: number; question: string; text: string; stopped: number | null; saved: boolean };
type Listen = { startedAt: number; me: boolean; cleared: number } | null;
type DictJob = { startedAt: number; stoppedAt: number | null; text: string };
type Msg = { role: "user" | "assistant"; content: string; meta?: string; error?: boolean };

const novaJobs = new Map<number, NovaJob>();
const aiJobs = new Map<number, AiJob>();
const dictJobs = new Map<number, DictJob>();
const answeredLines = new Set<string>();
let nextJob = 1;
let listen: Listen = null;

const THINK_MS = 350, CALL_MS = 650, SETTLE_MS = 250, STREAM_DELAY_MS = 400, CHARS_PER_S = 150, DICTATE_MAX_MS = 45_000, TRANSCRIBE_MS = 900;
const SPOKEN = ["Create a note called meeting ideas", "What can you do?", "Run the morning briefing workflow", "Tell me about NOVA", "List my notes", "What's on my calendar today?"];

/* ---------------- Nova chat ---------------- */
const HIST = "assistant.history", PENDING = "assistant.pending";
const history = () => get<NovaMessage[]>(HIST, () => []);
const pending = () => get<NovaDraft | null>(PENDING, () => null);
const stamp = () => Date.now() / 1000;
const record = (m: NovaMessage) => put(HIST, [...history(), m].slice(-40));
const isBusy = () => [...novaJobs.values()].some((j) => !j.saved);

function stepsAt(job: NovaJob, elapsed: number): NovaStep[] {
  const calls = job.reply.calls;
  const out: NovaStep[] = [{ id: 0, kind: "think", name: "think", label: "Understanding your request", args: {}, status: elapsed >= THINK_MS ? "ok" : "running", text: "", ms: Math.min(elapsed, THINK_MS) }];
  calls.forEach((c, i) => {
    const start = THINK_MS + i * CALL_MS;
    if (elapsed < start) return;
    const approval = c.name === "approval";
    const done = elapsed >= start + CALL_MS - 100;
    out.push({ id: i + 1, kind: approval ? "approval" : "tool", name: c.name, label: c.label, args: c.args, text: done || approval ? c.text : "",
      status: approval ? (done ? "waiting" : "running") : done ? (job.reply.ok || i < calls.length - 1 ? "ok" : "failed") : "running", ms: approval ? 0 : done ? 180 + ((i * 97) % 300) : 0 });
  });
  return out;
}
const finishAt = (job: NovaJob) => THINK_MS + Math.max(job.reply.calls.length, 1) * CALL_MS + SETTLE_MS;

function novaSend(text: string): number {
  const t = String(text ?? "").trim();
  if (!t) throw fail("Type something first.");
  if (t.length > 2000) throw fail("That is too long (the limit is 2000 characters).");
  if (isBusy()) throw fail("I'm still working on your last request.");
  const waiting = pending();
  let reply: Reply;
  if (waiting && /^(yes|yep|yeah|send( it)?|confirm|go ahead|do it|ok(ay)?)\b/i.test(t)) {
    put(PENDING, null);
    reply = { ok: true, calls: [{ name: waiting.tool, label: "Send email", args: { to: waiting.fields.to }, text: "Sent" }], say: `Done, your email to ${waiting.fields.to || "the recipient"} is on its way. (Demo mode: nothing actually leaves your browser.)` };
  } else if (waiting && /^(no|nope|cancel|discard|stop|don'?t)\b/i.test(t)) {
    put(PENDING, null);
    reply = { ok: true, calls: [], say: "Okay, cancelled" };
  } else if (!waiting && /^(yes|yep|yeah|ok(ay)?)\W*$/i.test(t)) {
    reply = { ok: true, calls: [], say: "Yes to what? Nothing is waiting for your approval right now." };
  } else {
    reply = respond(t);
    put(PENDING, reply.draft ?? null);
  }
  const id = nextJob++;
  record({ role: "user", text: t, ok: true, at: stamp() });
  novaJobs.set(id, { startedAt: Date.now(), reply, saved: false });
  return id;
}

function novaPoll(id: number): NovaPoll {
  const job = novaJobs.get(Number(id));
  if (!job) return { status: "unknown" };
  const elapsed = Date.now() - job.startedAt;
  if (elapsed < finishAt(job)) return { status: "running", steps: stepsAt(job, elapsed) };
  const steps = stepsAt(job, finishAt(job)).filter((s) => s.kind !== "think" || job.reply.calls.length > 0);
  const draft = job.reply.ok ? job.reply.draft ?? null : null;
  if (!job.saved && job.reply.web && typeof window !== "undefined") window.dispatchEvent(new CustomEvent("nova-web-search", { detail: { query: job.reply.web } }));
  if (!job.saved) { novaJobs.set(Number(id), { ...job, saved: true }); record({ role: "assistant", text: job.reply.say, ok: job.reply.ok, at: stamp(), steps, draft }); }
  return { status: "done", ok: job.reply.ok, say: job.reply.say, confirm: Boolean(draft), steps, draft };
}

function editDraft(fields: unknown) {
  const cur = pending();
  if (!cur) return { ok: false, say: "There's nothing waiting to be edited.", draft: null };
  const next: NovaDraft = { ...cur, fields: { ...cur.fields, ...Object.fromEntries(Object.entries((fields ?? {}) as Record<string, unknown>).map(([k, v]) => [k, String(v)])) } };
  put(PENDING, next);
  return { ok: true, say: "Updated", draft: next };
}

/* ---------------- AI settings ---------------- */
type Prov = { name: string; keyUrl: string; model: string; models: [string, boolean][]; stt: string };
const PROVIDERS: Record<string, Prov> = {
  openrouter: { name: "OpenRouter", keyUrl: "openrouter.ai/keys", model: "meta-llama/llama-3.3-70b-instruct:free", stt: "",
    models: [["meta-llama/llama-3.3-70b-instruct:free", true], ["google/gemma-3-27b-it:free", true], ["deepseek/deepseek-chat-v3:free", true], ["mistralai/mistral-small-3.2-24b-instruct:free", true], ["anthropic/claude-sonnet-4.5", false], ["openai/gpt-4o-mini", false]] },
  gemini: { name: "Google Gemini", keyUrl: "aistudio.google.com/apikey", model: "gemini-2.0-flash", stt: "",
    models: [["gemini-2.0-flash", false], ["gemini-2.0-flash-lite", false], ["gemini-1.5-pro", false], ["gemini-1.5-flash", false]] },
  groq: { name: "Groq", keyUrl: "console.groq.com/keys", model: "llama-3.3-70b-versatile", stt: "whisper-large-v3-turbo",
    models: [["llama-3.3-70b-versatile", false], ["llama-3.1-8b-instant", false], ["gemma2-9b-it", false], ["mixtral-8x7b-32768", false]] },
  mistral: { name: "Mistral", keyUrl: "console.mistral.ai/api-keys", model: "mistral-small-latest", stt: "",
    models: [["mistral-small-latest", false], ["mistral-large-latest", false], ["open-mistral-nemo", false]] },
  cerebras: { name: "Cerebras", keyUrl: "cloud.cerebras.ai", model: "llama-3.3-70b", stt: "", models: [["llama-3.3-70b", false], ["llama3.1-8b", false]] },
  custom: { name: "Custom / local (OpenAI-compatible)", keyUrl: "", model: "", stt: "", models: [] },
};
type Cfg = ProvidersResp["config"];
const CFG_DEFAULT: Cfg = { provider: "groq", models: {}, customBase: "", fallback: true, stt: { provider: "groq", model: "", language: "en" }, saveToNotes: true, saveTranscript: false };
const config = () => get<Cfg>("ai.config", () => CFG_DEFAULT);
const keys = () => get<Record<string, boolean>>("ai.keys", () => ({ openrouter: true, gemini: true, groq: true }));

function validateConfig(raw: unknown): Cfg {
  const c = (raw ?? {}) as Partial<Cfg>;
  const out: Cfg = { ...CFG_DEFAULT, ...c, stt: { ...CFG_DEFAULT.stt, ...(c.stt ?? {}) }, models: { ...(c.models ?? {}) } };
  if (!(out.provider in PROVIDERS)) throw fail("Unknown provider");
  if (out.stt.language !== "hi") out.stt = { ...out.stt, language: "en" };
  if (typeof out.customBase !== "string" || out.customBase.length > 300) throw fail("That address looks wrong");
  return { ...out, fallback: Boolean(out.fallback), saveToNotes: Boolean(out.saveToNotes), saveTranscript: Boolean(out.saveTranscript) };
}
function providerRow(id: string): ProviderInfo {
  const v = PROVIDERS[id], cfg = config(), override = cfg.models[id] ?? "";
  return { id, name: v.name, keyUrl: v.keyUrl, hasKey: Boolean(keys()[id]), override, auto: v.model, modelCount: v.models.length, model: override || v.model, sttAuto: v.stt };
}
const providers = (note?: string): ProvidersResp => ({ providers: Object.keys(PROVIDERS).map(providerRow), config: config(), keyStore: "browser", ...(note ? { note } : {}) });
const activeProvider = () => { const c = config().provider; return keys()[c] ? c : Object.keys(PROVIDERS).find((k) => keys()[k]) ?? ""; };

const PREFS_DEFAULT: AnswerPrefs = { auto: true, speed: "instant", length: "brief", fontSize: 16 };
const prefs = () => ({ ...PREFS_DEFAULT, ...get<Partial<AnswerPrefs>>("ai.prefs", () => ({})) });
function setPrefs(raw: unknown): AnswerPrefs {
  const out: Record<string, unknown> = { ...prefs() };
  const ok: Record<string, (v: unknown) => boolean> = {
    auto: (v) => typeof v === "boolean", speed: (v) => ["instant", "fast", "normal"].includes(String(v)), length: (v) => ["brief", "detailed"].includes(String(v)),
    fontSize: (v) => Number.isInteger(v) && (v as number) >= 12 && (v as number) <= 32,
  };
  for (const [k, v] of Object.entries((raw ?? {}) as Record<string, unknown>)) {
    if (!(k in ok)) continue;
    if (!ok[k](v)) throw fail(`Invalid value for “${k}”`);
    out[k] = v;
  }
  return put("ai.prefs", out as AnswerPrefs);
}

/* ---------------- call helper (ai.*) ---------------- */
const aiHistory = () => get<Msg[]>("ai.history", () => []);
function visibleLines() {
  if (!listen) return [];
  return scriptLines(listen.startedAt).filter((l) => listen!.me || l.speaker === "Them");
}
function aiSend(text: string, useTranscript: boolean): number {
  if ([...aiJobs.values()].some((j) => !j.saved && j.stopped === null && aiProgress(j).done === false)) throw fail("Still answering the previous question");
  let q = String(text ?? "").trim();
  if (useTranscript || !q) q = [...visibleLines()].reverse().find((l) => l.speaker === "Them")?.text ?? q;
  if (!q) throw fail("Type a question first.");
  return startAi(q);
}
function startAi(question: string): number {
  const id = nextJob++;
  aiJobs.set(id, { startedAt: Date.now(), question, text: callAnswer(question, prefs().length === "detailed"), stopped: null, saved: false });
  return id;
}
function aiProgress(j: AiJob): { text: string; done: boolean } {
  const end = j.stopped ?? Date.now();
  const n = Math.floor(Math.max(0, end - j.startedAt - STREAM_DELAY_MS) / 1000 * CHARS_PER_S);
  if (n >= j.text.length) return { text: j.text, done: true };
  const cut = j.text.slice(0, n), sp = cut.lastIndexOf(" ");
  return { text: sp > 0 && n > 0 ? cut.slice(0, sp) : cut, done: false };
}
function aiPoll(id: number) {
  const j = aiJobs.get(Number(id));
  if (!j) throw fail("No such request");
  const { text, done } = aiProgress(j);
  const prov = PROVIDERS[activeProvider() || "groq"], model = config().models[activeProvider()] || prov.model;
  const status = done ? "done" : j.stopped !== null ? "stopped" : "running";
  if (status !== "running" && !j.saved) {
    aiJobs.set(Number(id), { ...j, saved: true });
    put("ai.history", [...aiHistory(), { role: "user" as const, content: j.question }, { role: "assistant" as const, content: text, meta: `${prov.name} · ${model}` }].slice(-40));
  }
  return { status, text, error: "", provider: prov.name, model };
}
function aiCurrent() {
  if (!listen || !prefs().auto) return null;
  const q = visibleLines().find((l) => l.question && !answeredLines.has(`${listen!.startedAt}:${l.at}`));
  if (q) { answeredLines.add(`${listen.startedAt}:${q.at}`); return { jobId: startAi(q.text), question: q.text }; }
  return null;
}
function listenState(): ListenState {
  const lines = visibleLines();
  const last = lines.length ? Date.now() - listen!.startedAt - lines[lines.length - 1].at * 1000 : 0;
  return { listening: listen ? { them: true, me: listen.me } : {}, error: "", total: Math.max(0, lines.length - (listen?.cleared ?? 0)),
    level: listen ? Math.round((0.12 + 0.3 * Math.abs(Math.sin(Date.now() / 450))) * 1000) / 1000 : 0, heardAgo: listen && lines.length ? Math.round(last / 100) / 10 : null, speaking: listen ? last < 2500 : false, vad: "silero" };
}
function dictatePoll(id: number) {
  const j = dictJobs.get(Number(id));
  if (!j) throw fail("No such recording");
  const stopped = j.stoppedAt ?? (Date.now() - j.startedAt > DICTATE_MAX_MS ? Date.now() : null);
  if (stopped === null) return { status: "recording", text: "", error: "" };
  return Date.now() - stopped < TRANSCRIBE_MS ? { status: "transcribing", text: "", error: "" } : { status: "done", text: j.text, error: "" };
}

export const assistantHandlers: Handlers = {
  "assistant.send": (p) => ({ jobId: novaSend(p?.text) }),
  "assistant.poll": (p) => novaPoll(p?.jobId),
  "assistant.history": () => history(),
  "assistant.state": () => ({ confirm: !isBusy() && pending() !== null, busy: isBusy() }),
  "assistant.clear": () => { put(HIST, []); put(PENDING, null); return {}; },
  "assistant.cancel": () => { put(PENDING, null); record({ role: "assistant", text: "Okay, cancelled", ok: true, at: stamp() }); return { ok: true, say: "Okay, cancelled" }; },
  "assistant.editDraft": (p) => editDraft(p?.fields),
  "assistant.saveDraft": (p) => {
    const r = editDraft(p?.fields);
    if (!r.ok) return r;
    put(PENDING, null);
    const say = "Saved it as a draft in Gmail. I haven't sent it.";
    record({ role: "assistant", text: say, ok: true, at: stamp() });
    return { ok: true, say, draft: null };
  },

  "ai.context": () => {
    const id = activeProvider(), lines = visibleLines().length - (listen?.cleared ?? 0);
    return { ready: Boolean(id), provider: id ? PROVIDERS[id].name : "", model: id ? config().models[id] || PROVIDERS[id].model : "", meeting: false, agenda: false, context: false,
      prepNotes: 0, liveNotes: 0, transcriptLines: Math.max(0, lines), listening: listen !== null };
  },
  "ai.providers": () => providers(),
  "ai.setKey": (p) => {
    const id = String(p?.provider ?? ""), key = String(p?.key ?? "").trim();
    if (!(id in PROVIDERS)) throw fail("Unknown provider");
    if (!key || key.length > 500 || /\s/.test(key)) throw fail("That doesn't look like an API key");
    put("ai.keys", { ...keys(), [id]: true });      // the key itself is never stored
    return providers("Key accepted. This web demo keeps no keys and its replies are scripted; the desktop app talks to the real provider.");
  },
  "ai.removeKey": (p) => {
    const id = String(p?.provider ?? "");
    if (!(id in PROVIDERS)) throw fail("Unknown provider");
    put("ai.keys", { ...keys(), [id]: false });
    return providers();
  },
  "ai.config.set": (p) => { put("ai.config", validateConfig(p?.config)); return providers(); },
  "ai.models": (p) => {
    const id = String(p?.provider ?? "");
    if (!(id in PROVIDERS) || !keys()[id]) throw fail("Add an API key for this provider first");
    const v = PROVIDERS[id], override = config().models[id] ?? "";
    return { models: v.models.map(([m, free]) => ({ id: m, free })), auto: v.model, override, effective: override || v.model };
  },
  "ai.send": (p) => ({ jobId: aiSend(String(p?.text ?? ""), Boolean(p?.transcript)) }),
  "ai.poll": (p) => aiPoll(p?.jobId),
  "ai.stop": (p) => { const j = aiJobs.get(Number(p?.jobId)); if (j && j.stopped === null) aiJobs.set(Number(p.jobId), { ...j, stopped: Date.now() }); return null; },
  "ai.current": () => aiCurrent(),
  "ai.clear": () => { put("ai.history", []); return null; },
  "ai.history": () => aiHistory(),
  "ai.answerPrefs.get": () => prefs(),
  "ai.answerPrefs.set": (p) => setPrefs(p?.prefs),
  "ai.listen.start": (p) => { listen = { startedAt: Date.now(), me: Boolean(p?.me), cleared: 0 }; return null; },
  "ai.listen.stop": () => { listen = null; return null; },
  "ai.listen.state": () => listenState(),
  "ai.transcript": (p) => {
    const lines = visibleLines().slice(listen?.cleared ?? 0);
    return { lines: lines.slice(Number(p?.since ?? 0)).map((l) => ({ t: l.t, speaker: l.speaker, text: l.text, question: l.question })), total: lines.length };
  },
  "ai.transcript.clear": () => { if (listen) listen = { ...listen, cleared: visibleLines().length }; return null; },
  "ai.dictate.start": () => { const id = nextJob++; dictJobs.set(id, { startedAt: Date.now(), stoppedAt: null, text: SPOKEN[id % SPOKEN.length] }); return { jobId: id }; },
  "ai.dictate.poll": (p) => dictatePoll(p?.jobId),
  "ai.dictate.stop": (p) => { const j = dictJobs.get(Number(p?.jobId)); if (j && j.stoppedAt === null) dictJobs.set(Number(p.jobId), { ...j, stoppedAt: Date.now() }); return null; },
};
