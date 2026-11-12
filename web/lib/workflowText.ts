import type { Project, Step } from "./types";

export type Kind = { type: string; title: string; about: string; icon: string; make: (projects: Project[]) => Step };

// Plain-language names for every kind of step (what a non-technical person sees).
export const KINDS: Kind[] = [
  { type: "open_url", icon: "🌐", title: "Open a website", about: "Opens an address in your browser.", make: () => ({ type: "open_url", url: "https://" }) },
  { type: "start_project", icon: "▶", title: "Start one of my projects", about: "Opens your editor and terminals for a project you saved on the Projects page.",
    make: (p) => ({ type: "start_project", project: p[0]?.name ?? "" }) },
  { type: "check_port", icon: "⏳", title: "Wait until my app is ready", about: "Waits until something is running on this computer at a given number (port), then carries on.",
    make: () => ({ type: "check_port", port: 3000, timeout: 30 }) },
  { type: "wait", icon: "⏱", title: "Wait a few seconds", about: "Pauses before the next step.", make: () => ({ type: "wait", seconds: 2 }) },
  { type: "open_folder", icon: "📁", title: "Open a folder", about: "Shows a folder in your file manager.", make: () => ({ type: "open_folder", path: "~/Documents" }) },
  { type: "create_note", icon: "📝", title: "Create a note", about: "Adds a new note to your Notes. {date} turns into today’s date.", make: () => ({ type: "create_note", title: "New note", body: "" }) },
  { type: "run_command", icon: "⚙", title: "Run a program (advanced)", about: "Runs a command. Only use this if you know what the command does.", make: () => ({ type: "run_command", args: ["echo", "hello"] }) },
];
export const kind = (t: string) => KINDS.find((k) => k.type === t);

/** One friendly sentence per step. */
export function summary(s: Step): string {
  switch (s.type) {
    case "open_url": return `Open ${s.url || "a website"} in your browser`;
    case "open_folder": return `Open the folder ${s.path || "…"}`;
    case "start_project": return `Start your project “${s.project || "(choose one)"}”`;
    case "wait": return `Wait ${s.seconds} second${s.seconds === 1 ? "" : "s"}`;
    case "check_port": return `Wait until port ${s.port} on this computer is ${s.expect === "free" ? "free" : "ready"}`;
    case "create_note": return `Create the note “${s.title || "…"}”`;
    case "run_command": return `Run: ${(s.args as string[] | undefined)?.join(" ") ?? ""}`;
    default: return String(s.type);
  }
}

/** Things a person must still fill in before this step can run (client-side hint; the server re-checks). */
export function problem(s: Step, projects: Project[]): string | null {
  const text = (v: unknown) => typeof v === "string" && v.trim() !== "";
  switch (s.type) {
    case "open_url": return /^https?:\/\/.+/.test(String(s.url)) ? null : "Type a full address starting with http:// or https://";
    case "open_folder": return text(s.path) ? null : "Type the folder";
    case "start_project":
      if (projects.length === 0) return "You have no projects yet — create one on the Projects page";
      return projects.some((p) => p.name.toLowerCase() === String(s.project).toLowerCase()) ? null : "Choose one of your projects";
    case "wait": return typeof s.seconds === "number" && s.seconds >= 0 ? null : "Enter a number of seconds";
    case "check_port": return Number.isInteger(s.port) && Number(s.port) >= 1 && Number(s.port) <= 65535 ? null : "Enter a number between 1 and 65535";
    case "create_note": return text(s.title) ? null : "Give the note a title";
    case "run_command": return Array.isArray(s.args) && s.args.length > 0 ? null : "Type the command";
    default: return null;
  }
}

/** "npm run 'my script'" -> ["npm","run","my script"] (no shell is ever involved). */
export function splitArgs(line: string): string[] {
  const out: string[] = [];
  const re = /"([^"]*)"|'([^']*)'|(\S+)/g;
  let m: RegExpExecArray | null;
  while ((m = re.exec(line))) out.push(m[1] ?? m[2] ?? m[3]);
  return out;
}
export const joinArgs = (a: string[]) => a.map((x) => (/\s/.test(x) ? JSON.stringify(x) : x)).join(" ");
