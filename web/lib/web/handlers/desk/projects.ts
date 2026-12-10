// Projects (one-click dev environments), embedded web apps, and the virtual folder tree behind the folder picker.
import type { Project, StartResult } from "@/lib/types";
import { desktopOnly, fail, get, put, uid, type Handlers } from "../../store";

const HOME = "/home/user";
const PROJECTS = "desk.projects", WEBAPPS = "desk.webapps";

const seedProjects = (): Project[] => [
  { id: 1, name: "NOVA", folder: `${HOME}/Projects/nova`, editorCmd: "code .", terminalCmds: ["./start.sh", "cd web && pnpm dev"], ports: [3000, 8765], pinned: true },
  { id: 2, name: "OpenVoice Toolkit", folder: `${HOME}/Projects/openvoice`, editorCmd: "code .", terminalCmds: ["uv run python -m openvoice.server"], ports: [8000], pinned: true },
  { id: 3, name: "Lumen Labs Dashboard", folder: `${HOME}/Work/lumen-dashboard`, editorCmd: "code .", terminalCmds: ["pnpm dev", "docker compose up db redis"], ports: [5173, 5432, 6379], pinned: false },
  { id: 4, name: "Portfolio site", folder: `${HOME}/Projects/suraj-dev`, editorCmd: "code .", terminalCmds: ["pnpm astro dev"], ports: [4321], pinned: false },
  { id: 5, name: "FastAPI mentoring demo", folder: `${HOME}/Projects/mentee-api`, editorCmd: "nvim .", terminalCmds: ["uv run fastapi dev"], ports: [8001], pinned: false },
  { id: 6, name: "Dotfiles & scripts", folder: `${HOME}/.dotfiles`, editorCmd: "code .", terminalCmds: [], ports: [], pinned: false },
];
const projects = () => get<Project[]>(PROJECTS, seedProjects);

type WebApp = { id: string; name: string; url: string; host: string; open: boolean; chrome: boolean };
const app = (id: string, name: string, url: string, chrome = false): WebApp => ({ id, name, url, host: new URL(url).hostname.replace(/^www\./, ""), open: false, chrome });
const seedApps = (): WebApp[] => [
  app("gmail", "Gmail", "https://mail.google.com/"), app("calendar", "Google Calendar", "https://calendar.google.com/"), app("github", "GitHub", "https://github.com/"),
  app("linear", "Linear", "https://linear.app/"), app("notion", "Notion", "https://www.notion.so/"), app("youtube", "YouTube Music", "https://music.youtube.com/"),
  app("browser", "Browser", "https://duckduckgo.com/", true),
];
const apps = () => get<WebApp[]>(WEBAPPS, seedApps);
const normalizeUrl = (u: string): URL => {
  try { return new URL(/^https?:\/\//i.test(u) ? u : `https://${u}`); } catch { throw fail("That doesn't look like a web address."); }
};

// ---- virtual file tree for the folder picker
const TREE: Record<string, { folders: string[]; files?: [string, number][] }> = {
  [HOME]: { folders: ["Desktop", "Documents", "Downloads", "Music", "Pictures", "Projects", "Videos", "Work"], files: [[".bashrc", 4096]] },
  [`${HOME}/Projects`]: { folders: ["nova", "openvoice", "suraj-dev", "mentee-api"] },
  [`${HOME}/Projects/nova`]: { folders: ["assistant", "core", "tests", "web"], files: [["README.md", 8200], ["main.py", 5400], ["requirements.txt", 640], ["start.sh", 380]] },
  [`${HOME}/Work`]: { folders: ["lumen-dashboard", "invoices"] },
  [`${HOME}/Documents`]: { folders: ["NOVA", "Receipts", "Reading"], files: [["resume-2026.pdf", 188_000], ["notes-hackathon.txt", 2300]] },
  [`${HOME}/Documents/NOVA`]: { folders: ["meetings"], files: [["roadmap.md", 5100]] },
  [`${HOME}/Downloads`]: { folders: ["Albums"], files: [["architecture-v3.pdf", 2_400_000], ["demo-video-final.mp4", 84_000_000], ["invoice-1042.pdf", 88_000]] },
  [`${HOME}/Music`]: { folders: ["Rain Over Bangalore", "Small Hours", "Idle Cycles", "Signal Garden", "Boss Fight", "Podcasts"] },
  [`${HOME}/Pictures`]: { folders: ["Screenshots", "Coorg 2026"], files: [["avatar.png", 220_000]] },
  [`${HOME}/Videos`]: { folders: ["NOVA"] },
};
const join = (a: string, b: string) => `${a}/${b}`;
const parentOf = (p: string) => (p === "/" ? null : p.slice(0, p.lastIndexOf("/")) || "/");
function listDir(p: { path?: string; hidden?: boolean; files?: boolean }) {
  const path = (p.path ?? "").replace(/\/+$/, "") || HOME;
  const node = TREE[path] ?? { folders: [] };
  const folders = [...node.folders, ...(p.hidden && path === HOME ? [".config", ".dotfiles", ".ssh"] : [])].map((name) => ({ name, path: join(path, name) }));
  const files = (node.files ?? []).filter(([n]) => p.hidden || !n.startsWith(".")).map(([name, size]) => ({ name, path: join(path, name), size }));
  const places = ["Home", "Desktop", "Documents", "Downloads", "Music", "Pictures", "Projects", "Videos"].map((n) => ({ name: n, path: n === "Home" ? HOME : join(HOME, n) }));
  return { path, parent: path === HOME ? parentOf(HOME) : parentOf(path), folders, ...(p.files ? { files } : {}), fileCount: files.length, places };
}
function searchDirs(p: { query?: string; path?: string }) {
  const q = (p.query ?? "").trim().toLowerCase(), base = (p.path ?? HOME) || HOME;
  const hits = Object.entries(TREE).flatMap(([dir, n]) => n.folders.map((name) => ({ name, path: join(dir, name), where: dir })));
  return { results: hits.filter((h) => h.path.startsWith(base) && h.name.toLowerCase().includes(q)).slice(0, 40) };
}

const startResult = (p: Project): StartResult => ({
  ok: true, warnings: [],
  steps: [{ what: `Opened ${p.name} in ${p.editorCmd.split(" ")[0] || "your editor"}`, ok: true }, ...p.terminalCmds.map((c) => ({ what: `Ran ${c}`, ok: true })), ...p.ports.slice(0, 1).map((n) => ({ what: `Port ${n} is ready`, ok: true }))],
});

export const projectHandlers: Handlers = {
  "projects.list": () => projects(),
  "projects.save": (p: Partial<Project> & { id?: number | null }) => {
    const name = String(p.name ?? "").trim();
    if (!name) throw fail("Give the project a name.");
    const list = projects();
    const id = p.id ?? list.reduce((m, x) => Math.max(m, x.id), 0) + 1;
    const rec: Project = { id, name, folder: String(p.folder ?? ""), editorCmd: String(p.editorCmd ?? ""), terminalCmds: p.terminalCmds ?? [], ports: p.ports ?? [], pinned: !!p.pinned };
    put(PROJECTS, list.some((x) => x.id === id) ? list.map((x) => (x.id === id ? rec : x)) : [...list, rec]);
    return { id };
  },
  "projects.delete": (p: { id: number }) => { put(PROJECTS, projects().filter((x) => x.id !== Number(p.id))); return null; },
  "projects.setPinned": (p: { id: number; pinned: boolean }) => { put(PROJECTS, projects().map((x) => (x.id === Number(p.id) ? { ...x, pinned: !!p.pinned } : x))); return null; },
  "projects.start": (p: { id: number }) => {
    const proj = projects().find((x) => x.id === Number(p.id));
    if (!proj) throw fail("That project no longer exists.");
    return startResult(proj);
  },
  "webapps.list": () => apps(),
  "webapps.add": (p: { name: string; url: string }) => {
    const u = normalizeUrl(String(p.url ?? "").trim());
    const a = { ...app(`w-${uid()}`, String(p.name ?? "").trim() || u.hostname, u.href), open: true };
    put(WEBAPPS, [...apps(), a]);
    return a;
  },
  "webapps.remove": (p: { id: string }) => { put(WEBAPPS, apps().filter((a) => a.id !== p.id)); return null; },
  "webapps.show": (p: { id: string }) => { put(WEBAPPS, apps().map((a) => (a.id === p.id ? { ...a, open: true } : a))); return null; },
  "webapps.hide": () => null,
  "webapps.close": (p: { id: string }) => { put(WEBAPPS, apps().map((a) => (a.id === p.id ? { ...a, open: false } : a))); return null; },
  "webapps.nav": () => null,
  "webapps.info": (p: { id: string }) => { const a = apps().find((x) => x.id === p.id); return { title: a ? `${a.name} - ${a.host}` : "", url: a?.url ?? "" }; },
  "webapps.go": (p: { id: string; text: string }) => {
    const a = apps().find((x) => x.id === p.id), t = String(p.text ?? "").trim();
    if (!a || !t) return { result: "invalid" };
    return { result: a.chrome || !/^[\w.-]+\.[a-z]{2,}/i.test(t) || t.includes(a.host) ? "ok" : "external" };
  },
  "webapps.browser": () => { throw desktopOnly("Opening your browser"); },
  "fs.list": (p) => listDir(p),
  "fs.search": (p) => searchDirs(p),
};
