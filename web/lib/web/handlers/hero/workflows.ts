// Workflows: seeded automations, templates, and a simulated run whose log unfolds over a few seconds as the page polls status.
import type { LogLine, Recipe, RunStatus, Step, Workflow } from "@/lib/types";
import { fail, get, put, type Handlers } from "../../store";
import { createNote } from "./notes";

type Run = { runId: number; workflowId: number; name: string; steps: Step[]; startedAt: number; stoppedAt: number | null; applied: number[] };
type Entry = { at: number; step: number | null; level: LogLine["level"]; message: string; done?: number };

const WF_KEY = "workflows", RUN_KEY = "workflows.runs";
const STALE_MS = 90_000;      // a finished run stops being "the latest" after this long, so reloading the page doesn't show an old log forever

const SEED: Omit<Workflow, "id">[] = [
  { name: "Start my coding session", builtin: true, description: "Starts one of your projects, waits until it is ready, then opens it in your browser.",
    steps: [{ type: "start_project", project: "NOVA" }, { type: "wait", seconds: 2 }, { type: "check_port", port: 3000, timeout: 30 }, { type: "open_url", url: "http://localhost:3000" }] },
  { name: "Prepare for a meeting", builtin: true, description: "Creates a fresh note with an agenda to fill in, dated today.",
    steps: [{ type: "create_note", title: "Meeting notes {date}", body: "Agenda:\n\nAction items:\n" }] },
  { name: "Morning briefing", builtin: false, description: "Opens mail and calendar, then starts a daily plan note.",
    steps: [{ type: "open_url", url: "https://mail.google.com" }, { type: "open_url", url: "https://calendar.google.com" }, { type: "create_note", title: "Daily plan {date}", body: "Top 3:\n1. \n2. \n3. \n\nNotes:\n" }] },
  { name: "Deploy NOVA web", builtin: false, description: "Runs the checks, builds the site and opens the deployed page.",
    steps: [{ type: "run_command", args: ["pnpm", "lint"], cwd: "~/projects/nova/web" }, { type: "run_command", args: ["pnpm", "build"], cwd: "~/projects/nova/web" }, { type: "wait", seconds: 2 }, { type: "open_url", url: "http://localhost:3000" }] },
  { name: "Deep focus mode", builtin: false, description: "Opens your project folder, starts the dev server and leaves a note for what you are tackling.",
    steps: [{ type: "open_folder", path: "~/projects/nova" }, { type: "start_project", project: "NOVA" }, { type: "create_note", title: "Focus session {date}", body: "Goal for this block:\n" }] },
  { name: "Friday wrap-up", builtin: false, description: "Opens the weekly folder and drops in a review note.",
    steps: [{ type: "open_folder", path: "~/Documents/weekly" }, { type: "create_note", title: "Weekly review {date}", body: "Wins:\n\nMisses:\n\nNext week:\n" }, { type: "open_url", url: "https://github.com" }] },
];

export const TEMPLATES: Recipe[] = [
  { id: "project", name: "Start working on a project", icon: "▶", about: "Opens your editor and terminals, waits until your app is running, then opens it in the browser.", needs: "Choose your project and check the port number (the address number, e.g. 3000).",
    steps: [{ type: "start_project", project: "" }, { type: "wait", seconds: 2 }, { type: "check_port", port: 3000, timeout: 30 }, { type: "open_url", url: "http://localhost:3000" }] },
  { id: "morning", name: "Open my morning websites", icon: "☀", about: "Opens the websites you check first thing. Change the addresses to yours.", needs: "Replace the example addresses with your own.",
    steps: [{ type: "open_url", url: "https://mail.google.com" }, { type: "open_url", url: "https://calendar.google.com" }] },
  { id: "meeting", name: "Prepare for a meeting", icon: "✎", about: "Creates a fresh note with an agenda to fill in, dated today.", needs: "",
    steps: [{ type: "create_note", title: "Meeting notes {date}", body: "Agenda:\n\nAction items:\n" }] },
  { id: "folder", name: "Open my work folder", icon: "▣", about: "Opens a folder in your file manager.", needs: "Type the folder you want (for example /home/you/Documents).",
    steps: [{ type: "open_folder", path: "~/Documents" }] },
  { id: "restart", name: "Restart my dev server", icon: "↻", about: "Runs a command, waits for the port to come back, and opens the page.", needs: "Check the command and the port number.",
    steps: [{ type: "run_command", args: ["docker", "compose", "restart", "web"] }, { type: "check_port", port: 3000, timeout: 30 }, { type: "open_url", url: "http://localhost:3000" }] },
  { id: "standup", name: "Daily standup note", icon: "☰", about: "Creates a note with yesterday / today / blockers ready to fill in.", needs: "",
    steps: [{ type: "create_note", title: "Standup {date}", body: "Yesterday:\n\nToday:\n\nBlockers:\n" }] },
];

const list = () => get<Workflow[]>(WF_KEY, () => SEED.map((w, i) => ({ ...w, id: i + 1 })));
const runs = () => get<Run[]>(RUN_KEY, () => []);
const saveRun = (r: Run) => put(RUN_KEY, [...runs().filter((x) => x.runId !== r.runId), r].slice(-10));

export const listWorkflows = list;
export const findWorkflow = (name: string) => {
  const q = name.trim().toLowerCase();
  return q ? list().find((w) => w.name.toLowerCase() === q) ?? list().find((w) => w.name.toLowerCase().includes(q)) : undefined;
};

function describe(s: Step): string {
  switch (s.type) {
    case "open_url": return `Open ${s.url} in your browser`;
    case "open_folder": return `Open the folder ${s.path}`;
    case "start_project": return `Start your project “${s.project}”`;
    case "wait": return `Wait ${s.seconds} second${s.seconds === 1 ? "" : "s"}`;
    case "check_port": return `Wait until port ${s.port} is ready`;
    case "create_note": return `Create the note “${String(s.title)}”`;
    case "run_command": return `Run: ${((s.args as string[] | undefined) ?? []).join(" ")}`;
    default: return String(s.type);
  }
}
const today = () => new Date().toISOString().slice(0, 10);

/** The whole run as a timeline (ms from the start); polling just reveals the part that has already "happened". */
function timeline(steps: Step[]): { entries: Entry[]; total: number } {
  const entries: Entry[] = [];
  let t = 250;
  steps.forEach((s, i) => {
    const dur = s.type === "wait" ? Math.min(Number(s.seconds) || 1, 2.5) * 1000 : s.type === "check_port" ? 2000 : s.type === "start_project" ? 2400 : s.type === "run_command" ? 1800 : 900;
    entries.push({ at: t, step: i, level: "info", message: `Step ${i + 1} of ${steps.length}: ${describe(s)}` });
    if (s.type === "start_project") { entries.push({ at: t + dur * 0.35, step: i, level: "info", message: "  Opening editor…" }, { at: t + dur * 0.7, step: i, level: "info", message: "  Terminals ready" }); }
    if (s.type === "check_port") entries.push({ at: t + dur * 0.4, step: i, level: "info", message: `  Waiting for port ${s.port}…` }, { at: t + dur * 0.85, step: i, level: "info", message: `  Port ${s.port} is open` });
    if (s.type === "run_command") entries.push({ at: t + dur * 0.5, step: i, level: "info", message: `  $ ${((s.args as string[]) ?? []).join(" ")}` }, { at: t + dur * 0.8, step: i, level: "info", message: "  exit code 0" });
    t += dur;
    entries.push({ at: t, step: i, level: "ok", message: "Done", done: i });
    t += 200;
  });
  return { entries, total: t };
}
const clock = (ms: number) => new Date(ms).toTimeString().slice(0, 8);

function status(run: Run, since: number): RunStatus {
  const { entries, total } = timeline(run.steps);
  const elapsed = (run.stoppedAt ?? Date.now()) - run.startedAt;
  const shown = entries.filter((e) => e.at <= elapsed);
  const pending = shown.filter((e) => e.done !== undefined && !run.applied.includes(e.done));
  const effects = pending.filter((e) => run.steps[e.done!].type === "create_note");
  if (pending.length) {
    effects.forEach((e) => { const s = run.steps[e.done!]; createNote(String(s.title).replace("{date}", today()), String(s.body ?? "")); });
    saveRun({ ...run, applied: [...run.applied, ...pending.map((e) => e.done!)] });
  }
  const stopped = run.stoppedAt !== null;
  const lines: LogLine[] = shown.map((e) => ({ t: clock(run.startedAt + e.at), step: e.step, level: e.level, message: e.message }));
  if (stopped) lines.push({ t: clock(run.stoppedAt!), step: shown.length ? shown[shown.length - 1].step : 0, level: "warn", message: "Stopped" });
  const finished = !stopped && elapsed >= total;
  return { runId: run.runId, workflowId: run.workflowId, name: run.name, total: lines.length, log: lines.slice(since), status: stopped ? "stopped" : finished ? "ok" : "running" };
}

function checkSteps(name: unknown, steps: unknown): Step[] {
  if (typeof name !== "string" || !name.trim()) throw fail("Give your workflow a name.");
  if (!Array.isArray(steps) || steps.length === 0) throw fail("Add at least one step");
  if (steps.length > 100) throw fail("Too many steps (max 100)");
  return steps as Step[];
}

export const workflowHandlers: Handlers = {
  "workflows.list": () => list(),
  "workflows.templates": () => TEMPLATES,
  "workflows.save": (p) => {
    const steps = checkSteps(p?.name, p?.steps);
    const all = list();
    const fields = { name: String(p.name).trim(), description: String(p.description ?? ""), steps };
    if (p.id !== undefined && p.id !== null) {
      if (!all.some((w) => w.id === Number(p.id))) throw fail("Workflow not found");
      put(WF_KEY, all.map((w) => (w.id === Number(p.id) ? { ...w, ...fields } : w)));
      return { id: Number(p.id) };
    }
    const id = all.reduce((m, w) => Math.max(m, w.id), 0) + 1;
    put(WF_KEY, [...all, { id, builtin: false, ...fields }]);
    return { id };
  },
  "workflows.delete": (p) => {
    const w = list().find((x) => x.id === Number(p?.id));
    if (w?.builtin) throw fail("Built-in workflows can't be deleted.");
    put(WF_KEY, list().filter((x) => x.id !== Number(p?.id)));
    return null;
  },
  "workflows.validate": (p) => {
    try { checkSteps("x", p?.steps); return { valid: true, errors: [] }; } catch (e) { return { valid: false, errors: [(e as Error).message] }; }
  },
  "workflows.run": (p) => ({ runId: startRun(Number(p?.id)) }),
  "workflows.status": (p) => {
    const all = runs();
    const run = p?.runId !== undefined && p?.runId !== null ? all.find((r) => r.runId === Number(p.runId)) : all[all.length - 1];
    if (!run) { if (p?.runId !== undefined && p?.runId !== null) throw fail("Run not found"); return null; }
    const st = status(run, Number(p?.since ?? 0));
    if ((p?.runId === undefined || p?.runId === null) && st.status !== "running" && Date.now() - run.startedAt > STALE_MS) return null;
    return st;
  },
  "workflows.stop": (p) => {
    const first = runs().find((r) => r.runId === Number(p?.runId));
    if (!first || first.stoppedAt !== null || status(first, 0).status !== "running") return null;
    const fresh = runs().find((r) => r.runId === first.runId);      // status() may have recorded finished steps
    if (fresh) saveRun({ ...fresh, stoppedAt: Date.now() });
    return null;
  },
};

export function startRun(id: number): number {
  const w = list().find((x) => x.id === id);
  if (!w) throw fail("Workflow not found");
  const all = runs();
  if (all.some((r) => r.workflowId === id && status(r, 0).status === "running")) throw fail("This workflow is already running");
  const runId = all.reduce((m, r) => Math.max(m, r.runId), 0) + 1;
  saveRun({ runId, workflowId: id, name: w.name, steps: w.steps, startedAt: Date.now(), stoppedAt: null, applied: [] });
  return runId;
}
export const runningNow = (): string | null => { const r = runs().find((x) => status(x, 0).status === "running"); return r ? r.name : null; };
