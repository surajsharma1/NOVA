// Meeting Mode + screen recording: finished sessions with notes, plus a simulated running meeting (timer and live notes).
import type { MeetingNote, MeetingPrep, MeetingSession, MeetingState, RecState, Recording, StopResult } from "@/lib/types";
import { desktopOnly, fail, get, now, put, type Handlers } from "../../store";

const DAY = 864e5;
const SESSIONS = "desk.meeting.sessions", RUN = "desk.meeting.run", RECS = "desk.recordings", LAST = "desk.meeting.last", REC_STATE = "desk.rec.state", SCREEN = "desk.rec.remembered";

type Session = MeetingSession & { notes: MeetingNote[]; ended: boolean; noteIds: number[] };
type Run = { state: "running" | "paused"; sessionId: number; title: string; startedMs: number; banked: number; resumedMs: number };
type Live = { rec: RecState; startedMs: number; title: string; sessionId: number | null; audio: string };

const NOTE_CATALOG: Record<number, { title: string; body: string }> = {
  9001: { title: "NOVA roadmap Q1", body: "- Web demo for the hackathon\n- Voice latency under 600 ms\n- Provider router with automatic fallback" },
  9002: { title: "Retro talking points", body: "Went well: Silero VAD swap.\nNeeds work: mic permission flow on Wayland.\nTry: weekly dogfooding day." },
};

type Seed = { title: string; daysAgo: number; hour: number; min: number; agenda: string; context: string; notes: [number, string][] };
const SEEDS: Seed[] = [
  { title: "NOVA sprint planning", daysAgo: 1, hour: 10, min: 38, agenda: "1. Sprint goal\n2. Voice pipeline blockers\n3. Hackathon demo scope", context: "Two-week sprint, solo developer, demo due Friday.",
    notes: [[45, "Sprint goal: ship the public web demo and keep the desktop build stable."], [180, "Voice pipeline: wake word is solid, STT latency spikes on long utterances."], [420, "Decision: chunk audio at 20 s and stream partials to the UI."], [780, "Demo scope: notes, projects, meeting mode, music, assistant overlay. Skip vault."], [1260, "Action: write mock engine layer so the demo runs without Python."], [1900, "Action: record a 90 second walkthrough video."], [2200, "Risk: Docker panel needs fake data, no daemon in the browser."]] },
  { title: "Design review: assistant overlay", daysAgo: 2, hour: 15, min: 27, agenda: "Overlay states, motion, accessibility", context: "Review with Maya (design).",
    notes: [[60, "Maya likes the glass look but wants stronger contrast on the transcript text."], [210, "Listening state should pulse slower, 1.8 s feels calmer."], [540, "Add a visible 'working' trace for tool calls: collapsible, default closed."], [900, "Keyboard: Esc dismisses, Enter confirms the draft email."], [1380, "Action: contrast pass to WCAG AA, ship before Friday."]] },
  { title: "1:1 with Arjun - mentoring", daysAgo: 4, hour: 17, min: 52, agenda: "Career growth, open source, interview prep", context: "Weekly mentoring call.",
    notes: [[90, "Arjun is choosing between a backend role and an ML platform role."], [400, "Suggested building one small end to end project and writing about it."], [1000, "Reviewed his FastAPI side project: tests missing around auth."], [2100, "Next week: mock system design interview."]] },
  { title: "Customer call - Lumen Labs onboarding", daysAgo: 6, hour: 11, min: 45, agenda: "Pilot goals, integrations, pricing", context: "Pilot of NOVA for a 12 person dev team.",
    notes: [[120, "Lumen wants local-first: nothing leaves the laptop by default."], [480, "They use Linear and Slack, would like the assistant to read both."], [900, "Pricing: free during pilot, revisit after 6 weeks."], [1500, "Concern: how are API keys stored? Explained the keyring approach."], [2300, "Follow up: send security one pager and a pilot checklist."]] },
  { title: "Weekly sync - open source contributors", daysAgo: 9, hour: 19, min: 24, agenda: "Triage issues, release plan", context: "Community call.",
    notes: [[100, "17 open issues, 6 labelled good first issue."], [520, "Release 0.9 planned next Tuesday, changelog draft by Sunday."], [900, "Contributor asked for a plugin API for custom workflow steps."], [1300, "Agreed to document the step schema before opening the API."]] },
  { title: "Retro: voice latency experiments", daysAgo: 13, hour: 16, min: 31, agenda: "What we measured, what to keep", context: "Compared two STT providers and local VAD.",
    notes: [[70, "Local Silero VAD cut false triggers by about 40 percent."], [360, "Provider A is 300 ms faster but fails on Hinglish; keep provider B as default."], [840, "Keep: streaming partials. Drop: client side noise gate, it clipped soft speech."], [1500, "Next: benchmark on the noisy cafe recordings."]] },
];

function seedSessions(): Session[] {
  const base = Date.now();
  return SEEDS.map((s, i) => {
    const d = new Date(base - s.daysAgo * DAY); d.setHours(s.hour, 0, 0, 0);
    return { id: i + 1, title: s.title, startedAt: d.toISOString(), duration: s.min * 60 + 17, agenda: s.agenda, context: s.context, noteId: null, ended: true, noteIds: [],
      exportPath: `/home/user/Documents/NOVA/meetings/${d.toISOString().slice(0, 10)}-${s.title.toLowerCase().replace(/[^a-z0-9]+/g, "-")}.md`,
      notes: s.notes.map(([offset, text], n) => ({ id: i * 100 + n + 1, offset, text, wall: Math.floor(d.getTime() / 1000) + offset })) };
  });
}

const sessions = () => get<Session[]>(SESSIONS, seedSessions);
const saveSessions = (l: Session[]) => put(SESSIONS, l);
const nextId = (l: Session[]) => l.reduce((m, s) => Math.max(m, s.id), 0) + 1;
const toPublic = ({ notes, ended: _e, noteIds: _n, ...s }: Session): MeetingSession => ({ ...s, noteCount: notes.length });   // eslint-disable-line @typescript-eslint/no-unused-vars

const elapsedOf = (r: Run) => r.banked + (r.state === "running" ? (Date.now() - r.resumedMs) / 1000 : 0);
const runState = (): MeetingState => {
  const r = get<Run | null>(RUN, () => null);
  return r ? { state: r.state, sessionId: r.sessionId, title: r.title, elapsed: elapsedOf(r) } : { state: "idle", sessionId: null, title: "", elapsed: 0 };
};

/** Notes the "AI" jots down on its own while a simulated meeting runs: they appear as the timer passes their offset. */
const LIVE_SCRIPT: [number, string][] = [
  [8, "Meeting started, attendees joined."], [25, "Topic: scope for the web demo."], [55, "Keep everything local-first in the pitch."], [95, "Question raised: do we need accounts for the demo?"],
  [140, "Decision: no sign in, all data stays in the browser."], [200, "Action item: polish the first 30 seconds of the walkthrough."],
];
const liveNotes = (sid: number, elapsed: number): MeetingNote[] =>
  LIVE_SCRIPT.filter(([o]) => o <= elapsed).map(([offset, text], i) => ({ id: 900_000 + sid * 10 + i, offset, text, wall: Math.floor(Date.now() / 1000 - (elapsed - offset)) }));

function begin(p: { title?: string; agenda?: string; context?: string; noteIds?: number[] }): MeetingState {
  if (get<Run | null>(RUN, () => null)) throw fail("A meeting is already running.");
  const l = sessions(), id = nextId(l), title = (p.title ?? "").trim() || `Meeting ${new Date().toLocaleString([], { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" })}`;
  saveSessions([{ id, title, startedAt: new Date().toISOString(), duration: 0, agenda: p.agenda ?? "", context: p.context ?? "", noteId: null, ended: false, noteIds: p.noteIds ?? [], notes: [] }, ...l]);
  put<Run | null>(RUN, { state: "running", sessionId: id, title, startedMs: Date.now(), banked: 0, resumedMs: Date.now() });
  return runState();
}

function pauseResume(to: "paused" | "running"): MeetingState {
  const r = get<Run | null>(RUN, () => null);
  if (!r) throw fail("No meeting is running.");
  if (r.state !== to) put<Run | null>(RUN, to === "paused" ? { ...r, state: "paused", banked: elapsedOf(r) } : { ...r, state: "running", resumedMs: Date.now() });
  return runState();
}

function finish(): StopResult {
  const r = get<Run | null>(RUN, () => null);
  if (!r) throw fail("No meeting is running.");
  const dur = Math.round(elapsedOf(r));
  const all = sessions();
  const next = all.map((s) => (s.id === r.sessionId ? { ...s, ended: true, duration: dur, notes: [...liveNotes(s.id, dur), ...s.notes].sort((a, b) => a.offset - b.offset),
    exportPath: `/home/user/Documents/NOVA/meetings/${new Date().toISOString().slice(0, 10)}-${r.title.toLowerCase().replace(/[^a-z0-9]+/g, "-")}.md` } : s));
  saveSessions(next);
  put<Run | null>(RUN, null);
  const done = next.find((s) => s.id === r.sessionId);
  const out: StopResult = { sessionId: r.sessionId, duration: dur, exportPath: done?.exportPath };
  put(LAST, { ...out, title: r.title });
  return out;
}

function sessionDetail(id: number): MeetingSession {
  const s = sessions().find((x) => x.id === id);
  if (!s) throw fail("Session not found");
  const run = get<Run | null>(RUN, () => null);
  const notes = !s.ended && run?.sessionId === id ? [...liveNotes(id, elapsedOf(run)), ...s.notes].sort((a, b) => a.offset - b.offset) : s.notes;
  return { ...toPublic(s), notes };
}

function prepOf(id: number): MeetingPrep {
  const s = sessions().find((x) => x.id === id);
  if (!s) throw fail("Session not found");
  return { agenda: s.agenda ?? "", context: s.context ?? "", notes: s.noteIds.map((n) => ({ id: n, title: NOTE_CATALOG[n]?.title ?? `Note ${n}`, body: NOTE_CATALOG[n]?.body ?? "" })) };
}

function setPrep(p: { id: number; agenda?: string; context?: string; attach?: number[]; detach?: number[] }): MeetingPrep {
  const next = sessions().map((s) => {
    if (s.id !== p.id) return s;
    const ids = [...s.noteIds.filter((n) => !(p.detach ?? []).includes(n)), ...(p.attach ?? []).filter((n) => !s.noteIds.includes(n))];
    return { ...s, agenda: p.agenda ?? s.agenda, context: p.context ?? s.context, noteIds: ids };
  });
  saveSessions(next);
  return prepOf(p.id);
}

// ---- recordings
const seedRecs = (): Recording[] => {
  const s = sessions();
  return [s[0], s[3]].map((m, i) => ({ id: i + 1, sessionId: m.id, title: m.title, mode: "screen" as const, audio: i ? "both" : "mic", path: `/home/user/Videos/NOVA/${m.title.replace(/\W+/g, "-")}.mp4`,
    startedWall: Math.floor(new Date(m.startedAt).getTime() / 1000), duration: m.duration, size: (180 + i * 140) * 1048576, error: "", status: "ready" as const }));
};
const recs = () => get<Recording[]>(RECS, seedRecs);
const idleRec: RecState = { status: "idle", recordingId: null, message: "" };

function recState(): RecState {
  const l = get<Live | null>(REC_STATE, () => null);
  if (!l) return idleRec;
  return l.rec.status === "starting" && Date.now() - l.startedMs > 1200 ? { status: "recording", recordingId: l.rec.recordingId, message: "" } : l.rec;
}

function recStart(p: { audio?: string; title?: string; sessionId?: number | null; remember?: boolean }): RecState {
  if (get<Live | null>(REC_STATE, () => null)) throw fail("Already recording.");
  if (p.remember) put(SCREEN, true);
  const id = recs().reduce((m, r) => Math.max(m, r.id), 0) + 1;
  const rec: RecState = { status: "starting", recordingId: id, message: get(SCREEN, () => false) ? "Starting with your remembered screen…" : "Waiting for screen selection…" };
  put<Live | null>(REC_STATE, { rec, startedMs: Date.now(), title: p.title ?? "Screen recording", sessionId: p.sessionId ?? null, audio: p.audio ?? "none" });
  return rec;
}

function recStop(): RecState {
  const l = get<Live | null>(REC_STATE, () => null);
  if (!l) return idleRec;
  const dur = Math.max(1, Math.round((Date.now() - l.startedMs) / 1000));
  put(RECS, [...recs(), { id: l.rec.recordingId ?? 0, sessionId: l.sessionId, title: l.title, mode: "screen", audio: l.audio, path: `/home/user/Videos/NOVA/${l.title.replace(/\W+/g, "-")}.mp4`,
    startedWall: Math.floor(l.startedMs / 1000), duration: dur, size: dur * 190_000, error: "", status: "ready" } satisfies Recording]);
  put<Live | null>(REC_STATE, null);
  return idleRec;
}

export const meetingHandlers: Handlers = {
  "meeting.state": () => runState(),
  "meeting.start": (p) => begin(p),
  "meeting.pause": () => pauseResume("paused"),
  "meeting.resume": () => pauseResume("running"),
  "meeting.stop": () => finish(),
  "meeting.lastStop": () => get<(StopResult & { title: string }) | null>(LAST, () => null),
  "meeting.addNote": (p: { text: string }) => {
    const r = get<Run | null>(RUN, () => null);
    if (!r) throw fail("No meeting is running.");
    const text = String(p.text ?? "").trim();
    if (!text) throw fail("Write something first.");
    const note: MeetingNote = { id: now() * 10 + Math.floor(Math.random() * 10), offset: Math.round(elapsedOf(r)), text, wall: now() };
    saveSessions(sessions().map((s) => (s.id === r.sessionId ? { ...s, notes: [...s.notes, note] } : s)));
    return note;
  },
  "meeting.sessions": () => sessions().filter((s) => s.ended).sort((a, b) => b.startedAt.localeCompare(a.startedAt)).map(toPublic),
  "meeting.session": (p: { id: number }) => sessionDetail(Number(p.id)),
  "meeting.deleteSession": (p: { id: number }) => {
    if (get<Run | null>(RUN, () => null)?.sessionId === Number(p.id)) throw fail("Stop the meeting before deleting it");
    saveSessions(sessions().filter((s) => s.id !== Number(p.id)));
    return null;
  },
  "meeting.prep": (p: { id: number }) => prepOf(Number(p.id)),
  "meeting.setPrep": (p) => setPrep({ ...p, id: Number(p.id) }),
  "recording.state": () => recState(),
  "recording.start": (p) => recStart(p),
  "recording.stop": () => recStop(),
  "recording.list": (p: { sessionId?: number }) => recs().filter((r) => p?.sessionId === undefined || r.sessionId === p.sessionId),
  "recording.forget": (p: { id: number }) => { put(RECS, recs().filter((r) => r.id !== Number(p.id))); return null; },
  "recording.open": () => { throw desktopOnly("Playing a recording"); },
  "recording.openFolder": () => { throw desktopOnly("Opening the recordings folder"); },
  "recording.screenMemory": () => ({ remembered: get(SCREEN, () => false) }),
  "recording.forgetScreen": () => { put(SCREEN, false); return null; },
};
