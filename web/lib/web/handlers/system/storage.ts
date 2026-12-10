// Storage page: static-but-believable disks, cleanup catalog, a scripted cleanup job and a browsable fake home folder.
import { desktopOnly, fail, get, now, put, type Handlers } from "../../store";

const MB = 1024 ** 2, GB = 1024 ** 3;
const SIZES_KEY = "sys.storage.sizes", JOB_KEY = "sys.storage.job", DISKS_KEY = "sys.storage.disks", GONE_KEY = "sys.storage.removed";
const HOME = "/home/user", STEP_MS = 450;

type Level = "ok" | "warn" | "high" | "critical";
type Disk = { mount: string; total: number; used: number; free: number; percent: number; level: Level };
const disk = (mount: string, total: number, used: number): Disk => {
  const percent = Math.round((used / total) * 100);
  return { mount, total, used, free: total - used, percent, level: percent >= 95 ? "critical" : percent >= 85 ? "high" : percent >= 70 ? "warn" : "ok" };
};
const seedDisks = (): Disk[] => [disk("/", 476 * GB, 301 * GB), disk("/home", 931 * GB, 842 * GB), disk("/mnt/archive", 1862 * GB, 604 * GB)];

const USER_ITEMS = [
  { id: "trash", label: "Trash (all drives)", hint: "Empties your trash folders. Trash is real disk space.", root: false, risky: false, riskNote: "" },
  { id: "user_cache", label: "User cache (~/.cache)", hint: "Apps rebuild this automatically; the next launch may be slower.", root: false, risky: false, riskNote: "" },
  { id: "dev_cache", label: "Developer caches (npm, pnpm)", hint: "Downloaded packages; fetched again on the next install.", root: false, risky: false, riskNote: "" },
  { id: "tmp_old", label: "Old temp files", hint: "Your files in /tmp older than 7 days.", root: false, risky: false, riskNote: "" },
  { id: "flatpak", label: "Unused Flatpak runtimes", hint: "Flatpak runtimes nothing uses any more.", root: false, risky: false, riskNote: "" },
];
const ROOT_ITEMS = [
  { id: "zypper_cache", label: "Zypper download cache", hint: "Downloaded packages; fetched again when needed.", root: true, risky: false, riskNote: "" },
  { id: "journal", label: "System journal", hint: "Keeps the last 7 days / 500 MB of logs.", root: true, risky: false, riskNote: "" },
  { id: "crash_logs", label: "Crash dumps + old logs", hint: "Core dumps, crash reports and rotated log archives.", root: true, risky: false, riskNote: "" },
  { id: "docker_build", label: "Docker build cache", hint: "Containers, volumes and tagged images are NOT touched.", root: true, risky: false, riskNote: "" },
  { id: "docker_images", label: "Docker dangling images", hint: "Untagged images only.", root: true, risky: false, riskNote: "" },
  { id: "snapper", label: "Btrfs snapshots (apply retention)", hint: "Uses your configured snapper limits; recent rollback points stay.", root: true, risky: true, riskNote: "removes old snapshots" },
  { id: "zypper_kernels", label: "Old kernels (zypper purge-kernels)", hint: "Keeps the running and the newest kernel.", root: true, risky: true, riskNote: "removes packages" },
];
const SEED_SIZES: Record<string, number> = {
  trash: 3.4 * GB, user_cache: 6.1 * GB, dev_cache: 2.7 * GB, tmp_old: 412 * MB, flatpak: 1.3 * GB,
  zypper_cache: 2.2 * GB, journal: 640 * MB, crash_logs: 380 * MB, docker_build: 4.8 * GB, docker_images: 412 * MB, snapper: 9.6 * GB, zypper_kernels: 520 * MB,
};
const LABELS = new Map([...USER_ITEMS, ...ROOT_ITEMS].map((i) => [i.id, i.label]));

/* ---- scripted job ---- */
type JobLine = { t: string; level: "info" | "ok" | "warn" | "error"; message: string };
type Job = { jobId: number; kind: "scan" | "clean"; dry: boolean; startedAt: number; lines: JobLine[]; freed: number; actions: string[]; applied: boolean };
const clock = (ms: number) => new Date(ms).toTimeString().slice(0, 8);
const fmt = (n: number) => (n >= GB ? `${(n / GB).toFixed(1)} GB` : `${Math.round(n / MB)} MB`);

function planLines(kind: "scan" | "clean", dry: boolean, ids: string[], sizes: Record<string, number>, start: number): { lines: JobLine[]; freed: number } {
  const out: JobLine[] = [];
  const at = (level: JobLine["level"], message: string) => out.push({ t: clock(start + out.length * STEP_MS), level, message });
  let freed = 0;
  if (kind === "scan") {
    at("info", "Measuring cleanable items…");
    for (const id of [...USER_ITEMS, ...ROOT_ITEMS].map((i) => i.id)) at("ok", `${LABELS.get(id)}: ${fmt(sizes[id] ?? 0)}`);
    at("info", "Reading Btrfs and SMART status…");
    at("ok", "Scan finished.");
    return { lines: out, freed };
  }
  at("info", dry ? "Preview: nothing will be deleted." : "Cleaning…");
  for (const id of ids) {
    const size = sizes[id] ?? 0;
    freed += size;
    at("ok", `${LABELS.get(id) ?? id}: ${dry ? "would free" : "freed"} ${fmt(size)}`);
  }
  at("ok", `${dry ? "Would free" : "Freed"} ${fmt(freed)} in total.`);
  return { lines: out, freed };
}

function health() {
  return { btrfs: { size: 476 * GB, used: 301 * GB, free: 168 * GB, unallocated: 41 * GB }, deviceErrors: 0, scrub: "finished 3 days ago, no errors", smart: [{ device: "/dev/nvme0n1", passed: true }, { device: "/dev/sda", passed: true }] };
}

function jobView(j: Job, since: number) {
  const shown = Math.min(j.lines.length, Math.floor((Date.now() - j.startedAt) / STEP_MS) + 1);
  const done = shown >= j.lines.length;
  const sizes = get<Record<string, number>>(SIZES_KEY, () => SEED_SIZES);
  let result: Record<string, unknown> = {};
  if (done && j.kind === "scan") {
    result = {
      sizes: Object.fromEntries(USER_ITEMS.map((i) => [i.id, sizes[i.id] ?? 0])),
      rootSizes: Object.fromEntries(ROOT_ITEMS.map((i) => [i.id, sizes[i.id] ?? 0])), rootNotes: {}, health: health(),
    };
  }
  return { jobId: j.jobId, kind: j.kind, dry: j.dry, status: done ? "ok" : "running", freed: done ? j.freed : 0, log: j.lines.slice(since, shown), total: shown, result };
}

function settle(j: Job): Job {                                   // a finished real cleanup shrinks the sizes and frees disk space once
  if (j.kind !== "clean" || j.dry || j.applied || Date.now() - j.startedAt < j.lines.length * STEP_MS) return j;
  const sizes = get<Record<string, number>>(SIZES_KEY, () => SEED_SIZES);
  put(SIZES_KEY, { ...sizes, ...Object.fromEntries(j.actions.map((id) => [id, 0])) });
  freeSpace(j.freed);
  return put(JOB_KEY, { ...j, applied: true });
}
function freeSpace(bytes: number) {
  const disks = get<Disk[]>(DISKS_KEY, seedDisks);
  put(DISKS_KEY, disks.map((d) => (d.mount === "/" ? disk(d.mount, d.total, Math.max(0, d.used - bytes)) : d)));
}

/* ---- fake file tree ---- */
type Node = { name: string; size: number; children?: Node[] };
const dir = (name: string, ...children: Node[]): Node => ({ name, size: children.reduce((n, c) => n + c.size, 0), children });
const file = (name: string, size: number): Node => ({ name, size });
const TREE: Node = dir("", dir("home", dir("suraj",
  dir("Projects", dir("NOVA", dir(".venv", file("torch-cuda-libs.so", 2.3 * GB)), dir("models", file("functiongemma-270m.gguf", 0.9 * GB), file("kokoro-v1.0.onnx", 330 * MB), file("silero_vad.onnx", 2 * MB)),
      dir("web", dir("node_modules", file("next-swc.linux-x64.node", 118 * MB), file("three.module.js", 1.2 * MB), file("(18,204 more files)", 980 * MB)), dir(".next", file("cache.pack", 640 * MB))), file("nova.db", 38 * MB)),
    dir("hackathon-demo", dir("node_modules", file("(packages)", 720 * MB)), file("demo-reel.mov", 1.4 * GB)), dir("dotfiles", file("(configs)", 6 * MB))),
  dir("Videos", dir("recordings", file("nova-demo-take1.mp4", 3.1 * GB), file("nova-demo-take2.mp4", 2.6 * GB), file("standup-2026-12-04.mp4", 1.1 * GB), file("pitch-rehearsal.mp4", 1.8 * GB)), file("hackathon-b-roll.mkv", 4.2 * GB)),
  dir("Downloads", file("openSUSE-Tumbleweed-DVD-x86_64.iso", 4.4 * GB), file("Docker_Desktop_installer.deb", 560 * MB), file("gemma-3-4b-it-q4.gguf", 2.5 * GB), file("conference-slides.zip", 310 * MB), file("invoice-nov.pdf", 280 * 1024)),
  dir(".cache", dir("huggingface", file("hub-models.bin", 3.2 * GB)), dir("pip", file("wheels", 1.6 * GB)), dir("mozilla", file("firefox-cache", 880 * MB)), dir("pnpm", file("store", 0.6 * GB))),
  dir(".local", dir("share", dir("Trash", file("old-venv.tar.zst", 2.1 * GB), file("screenshots", 1.3 * GB)), dir("nova", file("voiceprint.npy", 0.1 * MB), file("backgrounds", 14 * MB)))),
  dir("Pictures", file("wallpapers", 1.1 * GB), file("screenshots", 740 * MB)), dir("Documents", file("notes-archive.zip", 220 * MB), file("papers", 410 * MB)),
  dir("Music", file("flac-library", 6.8 * GB)))),
  dir("var", dir("lib", dir("docker", file("overlay2", 11.4 * GB)), dir("flatpak", file("runtime", 3.9 * GB))), dir("log", file("journal", 640 * MB))),
  dir("opt", dir("android-studio", file("(bundle)", 3.1 * GB))), dir("tmp", file("build-scratch", 412 * MB)));

const removedPaths = () => get<string[]>(GONE_KEY, () => []);
const gone = (p: string, removed: string[]) => removed.some((r) => p === r || p.startsWith(r + "/"));
const join = (base: string, name: string) => (base === "/" ? `/${name}` : `${base}/${name}`);

function prune(node: Node, path: string, removed: string[]): Node | null {
  if (gone(path, removed)) return null;
  if (!node.children) return node;
  const kids = node.children.map((c) => prune(c, join(path, c.name), removed)).filter((c): c is Node => c !== null);
  return { ...node, children: kids, size: kids.reduce((n, c) => n + c.size, 0) };
}
function resolve(path: string): Node {
  const root = prune(TREE, "/", removedPaths())!;
  const hit = path.split("/").filter(Boolean).reduce<Node | undefined>((n, part) => n?.children?.find((c) => c.name === part), root);
  if (!hit || !hit.children) throw fail("That folder is not available.");
  return hit;
}
const parentOf = (p: string) => (p === "/" ? null : p.slice(0, p.lastIndexOf("/")) || "/");

function collectFiles(node: Node, path: string, minBytes: number): { size: number; path: string }[] {
  if (!node.children) return node.size >= minBytes ? [{ size: node.size, path }] : [];
  return node.children.flatMap((c) => collectFiles(c, join(path, c.name), minBytes));
}

function browse(p: { path?: string | null }) {
  const path = p.path || HOME, node = resolve(path);
  const entries = node.children!.map((c) => ({ name: c.name, path: join(path, c.name), size: c.size, isDir: !!c.children })).sort((a, b) => b.size - a.size);
  return { path, parent: parentOf(path), total: node.size, entries, more: 0 };
}
function largest(p: { path?: string | null; minMb?: number }) {
  const path = p.path || HOME, node = resolve(path);
  const files = collectFiles(node, path, (p.minMb ?? 100) * MB).sort((a, b) => b.size - a.size).slice(0, 40);
  return { path, complete: true, files };
}

function remove(p: { paths?: string[]; mode?: string }) {
  if (!Array.isArray(p.paths)) throw fail("'paths' must be a list");
  const removed = removedPaths(), root = prune(TREE, "/", removed)!;
  const sizeOf = (path: string) => { try { return resolveAny(root, path); } catch { return 0; } };
  const freed = p.paths.reduce((n, x) => n + sizeOf(x), 0);
  put(GONE_KEY, [...removed, ...p.paths]);
  if (p.mode === "permanent") freeSpace(freed);
  return { done: p.paths, failed: [], freed: p.mode === "permanent" ? freed : 0 };
}
function resolveAny(root: Node, path: string): number {
  const hit = path.split("/").filter(Boolean).reduce<Node | undefined>((n, part) => n?.children?.find((c) => c.name === part), root);
  return hit?.size ?? 0;
}

export const storageHandlers: Handlers = {
  "storage.disks": () => ({ drives: get<Disk[]>(DISKS_KEY, seedDisks) }),
  "storage.catalog": () => [...USER_ITEMS, ...ROOT_ITEMS],
  "storage.helper": () => ({ problem: null }),
  "storage.start": (p) => {
    const kind: "scan" | "clean" = p.kind === "clean" ? "clean" : "scan";
    const actions: string[] = Array.isArray(p.actions) ? p.actions : [];
    if (kind === "clean" && actions.length === 0) throw fail("Choose what to clean");
    const prev = get<Job | null>(JOB_KEY, () => null);
    if (prev && Date.now() - prev.startedAt < prev.lines.length * STEP_MS) throw fail("A job is already running.");
    const sizes = get<Record<string, number>>(SIZES_KEY, () => SEED_SIZES), startedAt = Date.now();
    const { lines, freed } = planLines(kind, !!p.dry, actions, sizes, startedAt);
    const jobId = now();
    put(JOB_KEY, { jobId, kind, dry: !!p.dry, startedAt, lines, freed, actions, applied: false } satisfies Job);
    return { jobId };
  },
  "storage.job": (p) => {
    const job = get<Job | null>(JOB_KEY, () => null);
    if (!job) throw fail("No such job");
    return jobView(settle(job), typeof p?.since === "number" ? p.since : 0);
  },
  "storage.stop": () => ({ ok: true }),
  "storage.roots": () => [HOME, "/var", "/opt", "/tmp"],
  "storage.browse": browse,
  "storage.largest": largest,
  "storage.delete": remove,
  "storage.openFolder": () => { throw desktopOnly("Showing a file in the file manager"); },
};
