// Docker pages: a small believable dev stack held in state; actions toggle container state, logs are generated on the fly.
import { desktopOnly, fail, get, put, type Handlers } from "../../store";

const KEY = "sys.docker", IMG_KEY = "sys.docker.images", FIX_KEY = "sys.docker.fix";
const MIN = 60_000, HOUR = 3_600_000, DAY = 86_400_000;

type State = "running" | "exited" | "paused";
type Rec = {
  id: string; name: string; image: string; project: string; service: string; state: State; ports: string; health: "healthy" | "";
  createdMs: number; startedMs: number; finishedMs: number; cpu: number; memMiB: number; memLimitMiB: number; cmd: string; env: string[];
  mounts: { type: string; source: string; target: string; rw: boolean }[]; internalPort: string; hostPort: string; ip: string;
};
type Img = { id: string; repo: string; tag: string; mb: number; createdMs: number };

const hex = (seed: string) => { let h = 2166136261; const out: string[] = []; for (let i = 0; i < 12; i++) { h = Math.imul(h ^ (seed.charCodeAt(i % seed.length) + i), 16777619); out.push(((h >>> 0) & 15).toString(16)); } return out.join(""); };
const ago = (ms: number) => {
  const d = Date.now() - ms;
  if (d < MIN) return "less than a minute";
  if (d < HOUR) return `${Math.floor(d / MIN)} minutes`;
  if (d < DAY) return `${Math.floor(d / HOUR)} hours`;
  return `${Math.floor(d / DAY)} days`;
};
const mkRec = (r: Omit<Rec, "id" | "createdMs" | "startedMs" | "finishedMs"> & { upDays?: number; upHours?: number; downHours?: number }): Rec => {
  const t = Date.now(), { upDays = 0, upHours = 0, downHours = 0, ...rest } = r;
  const startedMs = t - upDays * DAY - upHours * HOUR;
  return { ...rest, id: hex(r.name), createdMs: t - 9 * DAY, startedMs, finishedMs: r.state === "exited" ? t - downHours * HOUR : 0 };
};
const seedContainers = (): Rec[] => [
  mkRec({ name: "nova-postgres", image: "postgres:16-alpine", project: "nova-dev", service: "postgres", state: "running", ports: "0.0.0.0:5432->5432/tcp", health: "healthy", cpu: 0.6, memMiB: 84, memLimitMiB: 15800, cmd: "docker-entrypoint.sh postgres", env: ["POSTGRES_DB", "POSTGRES_PASSWORD", "POSTGRES_USER", "PGDATA"], mounts: [{ type: "volume", source: "nova-dev_pgdata", target: "/var/lib/postgresql/data", rw: true }], internalPort: "5432/tcp", hostPort: "5432", ip: "172.19.0.2", upDays: 2, upHours: 3 }),
  mkRec({ name: "nova-redis", image: "redis:7-alpine", project: "nova-dev", service: "redis", state: "running", ports: "0.0.0.0:6379->6379/tcp", health: "healthy", cpu: 0.3, memMiB: 12, memLimitMiB: 15800, cmd: "docker-entrypoint.sh redis-server --appendonly yes", env: ["REDIS_ARGS"], mounts: [{ type: "volume", source: "nova-dev_redis", target: "/data", rw: true }], internalPort: "6379/tcp", hostPort: "6379", ip: "172.19.0.3", upDays: 2, upHours: 3 }),
  mkRec({ name: "nova-searxng", image: "searxng/searxng:latest", project: "nova-dev", service: "searxng", state: "running", ports: "0.0.0.0:8888->8080/tcp", health: "", cpu: 1.4, memMiB: 212, memLimitMiB: 15800, cmd: "/sbin/tini -- /usr/local/searxng/dockerfiles/docker-entrypoint.sh", env: ["SEARXNG_BASE_URL", "SEARXNG_SECRET", "UWSGI_WORKERS"], mounts: [{ type: "bind", source: "/home/user/Projects/NOVA/deploy/searxng", target: "/etc/searxng", rw: false }], internalPort: "8080/tcp", hostPort: "8888", ip: "172.19.0.4", upDays: 0, upHours: 7 }),
  mkRec({ name: "whisper-server", image: "ghcr.io/ggml-org/whisper.cpp:main", project: "nova-voice", service: "whisper", state: "exited", ports: "", health: "", cpu: 0, memMiB: 0, memLimitMiB: 15800, cmd: "whisper-server -m /models/ggml-base.en.bin --port 9000", env: ["WHISPER_THREADS"], mounts: [{ type: "bind", source: "/home/user/Projects/NOVA/models", target: "/models", rw: false }], internalPort: "9000/tcp", hostPort: "9000", ip: "", downHours: 52 }),
  mkRec({ name: "minio-dev", image: "minio/minio:latest", project: "", service: "", state: "exited", ports: "", health: "", cpu: 0, memMiB: 0, memLimitMiB: 15800, cmd: "minio server /data --console-address :9001", env: ["MINIO_ROOT_USER", "MINIO_ROOT_PASSWORD"], mounts: [{ type: "volume", source: "minio_data", target: "/data", rw: true }], internalPort: "9000/tcp", hostPort: "9100", ip: "", downHours: 120 }),
];
const seedImages = (): Img[] => {
  const t = Date.now();
  return [
    { id: hex("postgres"), repo: "postgres", tag: "16-alpine", mb: 274, createdMs: t - 18 * DAY },
    { id: hex("redis"), repo: "redis", tag: "7-alpine", mb: 61, createdMs: t - 24 * DAY },
    { id: hex("searxng"), repo: "searxng/searxng", tag: "latest", mb: 318, createdMs: t - 3 * DAY },
    { id: hex("whisper"), repo: "ghcr.io/ggml-org/whisper.cpp", tag: "main", mb: 1240, createdMs: t - 41 * DAY },
    { id: hex("minio"), repo: "minio/minio", tag: "latest", mb: 187, createdMs: t - 66 * DAY },
    { id: hex("node"), repo: "node", tag: "22-slim", mb: 226, createdMs: t - 12 * DAY },
    { id: hex("dangling1"), repo: "<none>", tag: "<none>", mb: 412, createdMs: t - 7 * DAY },
  ];
};

const containers = () => get<Rec[]>(KEY, seedContainers);
const images = () => get<Img[]>(IMG_KEY, seedImages);
const findRec = (ident: string) => {
  const r = containers().find((c) => c.name === ident || c.id === ident);
  if (!r) throw fail("That container no longer exists.");
  return r;
};
const size = (mb: number) => (mb >= 1000 ? `${(mb / 1024).toFixed(2)}GB` : `${Math.round(mb)}MB`);
const dockerDate = (ms: number) => new Date(ms).toISOString().replace("T", " ").slice(0, 19) + " +0000 UTC";

function status(r: Rec): string {
  if (r.state === "running") return `Up ${ago(r.startedMs)}${r.health ? " (healthy)" : ""}`;
  if (r.state === "paused") return `Up ${ago(r.startedMs)} (Paused)`;
  return `Exited (0) ${ago(r.finishedMs)} ago`;
}
function view(r: Rec) {
  return { id: r.id, name: r.name, image: r.image, state: r.state, status: status(r), ports: r.state === "running" ? r.ports : "", health: r.state === "running" ? r.health : "",
    project: r.project, service: r.service, configFiles: r.project ? [`/home/user/Projects/NOVA/deploy/${r.project}.compose.yml`] : [], created: dockerDate(r.createdMs), ranFor: `${ago(r.createdMs)} ago` };
}
const save = (list: Rec[]) => put(KEY, list);
const patch = (id: string, change: Partial<Rec>) => save(containers().map((c) => (c.id === id ? { ...c, ...change } : c)));

function overview() {
  const list = containers(), imgs = images();
  const used = (i: Img) => list.filter((c) => c.image === `${i.repo}:${i.tag}`).length;
  const running = list.filter((c) => c.state === "running").length;
  const total = imgs.reduce((n, i) => n + i.mb, 0), unused = imgs.filter((i) => used(i) === 0).reduce((n, i) => n + i.mb, 0);
  const services = [...new Set(list.filter((c) => c.project).map((c) => c.project))].flatMap((p) => list.filter((c) => c.project === p).map((c) => ({
    project: p, service: c.service, state: c.state, containers: [c.id], declared: true })));
  return {
    status: "ok", message: `${running} running, ${list.length - running} stopped`,
    containers: [...list].sort((a, b) => Number(a.state !== "running") - Number(b.state !== "running") || a.project.localeCompare(b.project) || a.name.localeCompare(b.name)).map(view),
    images: imgs.map((i) => ({ id: i.id, repo: i.repo, tag: i.tag, size: size(i.mb), created: `${ago(i.createdMs)} ago`, usedBy: used(i), dangling: i.repo === "<none>" })),
    usage: [
      { type: "Images", total: String(imgs.length), active: String(imgs.length - imgs.filter((i) => used(i) === 0).length), size: size(total), reclaimable: `${size(unused)} (${Math.round((unused / Math.max(total, 1)) * 100)}%)` },
      { type: "Containers", total: String(list.length), active: String(running), size: "1.8MB", reclaimable: "0B (0%)" },
      { type: "Local Volumes", total: "3", active: "2", size: "1.34GB", reclaimable: "412MB (30%)" },
      { type: "Build Cache", total: "46", active: "0", size: "3.12GB", reclaimable: "3.12GB" },
    ],
    services,
  };
}

function stats() {
  const jitter = (base: number, spread: number) => Math.max(0, base + (Math.random() - 0.5) * spread);
  return Object.fromEntries(containers().filter((c) => c.state === "running").map((c) => {
    const mem = jitter(c.memMiB, c.memMiB * 0.04);
    return [c.id, { cpu: Math.round(jitter(c.cpu, c.cpu * 0.8 + 0.3) * 100) / 100, memPct: Math.round((mem / c.memLimitMiB) * 10000) / 100, mem: `${mem.toFixed(1)}MiB`,
      net: `${(jitter(c.cpu * 40, 20)).toFixed(1)}kB / ${(jitter(c.cpu * 22, 10)).toFixed(1)}kB`, block: "0B / 4.1kB", pids: String(c.image.includes("searxng") ? 9 : 6) }];
  }));
}

const LINES: Record<string, string[]> = {
  postgres: ["LOG:  checkpoint starting: time", "LOG:  checkpoint complete: wrote 42 buffers (0.3%); 0 WAL file(s) added, 0 removed, 1 recycled", "LOG:  connection received: host=172.19.0.1 port=51402", "LOG:  connection authorized: user=nova database=nova"],
  redis: ["1:M * 100 changes in 300 seconds. Saving...", "1:M * Background saving started by pid 27", "1:C * DB saved on disk", "1:M * Background saving terminated with success"],
  searxng: ['INFO:searx.search.processors: engine "duckduckgo" returned 12 results', 'INFO:werkzeug: 172.19.0.1 "GET /search?q=nova+assistant&format=json HTTP/1.1" 200 -', 'WARNING:searx.engines.qwant: HTTP requests timeout (search duration : 3.0 s)', 'INFO:searx.search: 7 engines answered in 0.84 s'],
  whisper: ["whisper_init_from_file: loading model from '/models/ggml-base.en.bin'", "whisper_model_load: n_audio_ctx = 1500", "server listening at http://0.0.0.0:9000", "request: POST /inference (4.2 s of audio)", "whisper_print_timings: total time = 612.40 ms"],
  minio: ["API: http://172.17.0.2:9000  http://127.0.0.1:9000", "WebUI: http://172.17.0.2:9001", "Status: 1 Online, 0 Offline.", "Waiting for all MinIO sub-systems to be initialized.. possible cause (waiting for root credentials)"],
};
function logText(r: Rec, tail: number): string {
  const key = Object.keys(LINES).find((k) => r.image.includes(k)) ?? "postgres", tpl = LINES[key], step = 7000;
  const end = r.state === "exited" ? r.finishedMs : Date.now(), last = Math.floor(end / step);
  const n = Math.max(10, Math.min(tail, 2000, 400));
  return Array.from({ length: n }, (_, i) => {
    const tick = last - (n - 1 - i);
    return `${new Date(tick * step + (tick % 900)).toISOString().replace("Z", "000000Z")} ${tpl[((tick % tpl.length) + tpl.length) % tpl.length]}`;
  }).join("\n");
}

function inspect(p: { id: string }) {
  const r = findRec(p.id);
  return {
    name: r.name, image: r.image, created: new Date(r.createdMs).toISOString(), command: r.cmd, workdir: "/", state: r.state, startedAt: new Date(r.startedMs).toISOString(),
    exitCode: 0, health: r.state === "running" ? r.health : "", restartPolicy: "unless-stopped", restarts: 0,
    ports: r.ports ? [{ container: r.internalPort, host: `0.0.0.0:${r.hostPort}` }] : [],
    networks: [{ name: r.project ? `${r.project}_default` : "bridge", ip: r.state === "running" ? r.ip : "" }], mounts: r.mounts, envNames: [...r.env].sort(),
  };
}

const DONE: Record<string, string> = { start: "Started", stop: "Stopped", restart: "Restarted", kill: "Killed", pause: "Paused", unpause: "Unpaused", rm: "Removed", rmi: "Image removed" };
function action(p: { action: string; id: string; force?: boolean }) {
  if (p.action === "rmi") return removeImage(p.id, !!p.force);
  const r = findRec(p.id), t = Date.now();
  switch (p.action) {
    case "start": case "restart": case "unpause": patch(r.id, { state: "running", startedMs: p.action === "unpause" ? r.startedMs : t }); break;
    case "stop": case "kill": patch(r.id, { state: "exited", finishedMs: t }); break;
    case "pause": patch(r.id, { state: "paused" }); break;
    case "rm":
      if (r.state === "running" && !p.force) throw fail("It is still running. Stop it first, or use Force remove.");
      save(containers().filter((c) => c.id !== r.id)); break;
    default: throw fail("Unsupported action");
  }
  return { ok: true, message: DONE[p.action] };
}
function removeImage(ref: string, force: boolean) {
  const img = images().find((i) => i.id === ref || `${i.repo}:${i.tag}` === ref);
  if (!img) throw fail("That image no longer exists.");
  if (!force && containers().some((c) => c.image === `${img.repo}:${img.tag}`)) throw fail("A container still uses this image. Remove that container first, or use Force remove.");
  put(IMG_KEY, images().filter((i) => i.id !== img.id));
  return { ok: true, message: DONE.rmi };
}
function prune(p: { what: string }) {
  if (p.what === "containers") {
    const before = containers().length;
    save(containers().filter((c) => c.state === "running"));
    return { ok: true, message: before === containers().length ? "Cleaned up." : "Cleaned up. Freed 1.8MB." };
  }
  if (p.what !== "images") throw fail("Unsupported cleanup");
  const dangling = images().filter((i) => i.repo === "<none>");
  put(IMG_KEY, images().filter((i) => i.repo !== "<none>"));
  return { ok: true, message: dangling.length ? `Cleaned up. Freed ${size(dangling.reduce((n, i) => n + i.mb, 0))}.` : "Cleaned up." };
}

const ps = () => {
  const list = containers().filter((c) => c.state === "running");
  return { status: "ok", message: `${list.length} container${list.length === 1 ? "" : "s"} running`, containers: list.map((c) => ({ id: c.id, name: c.name, image: c.image, status: status(c), ports: c.ports })) };
};

export const dockerHandlers: Handlers = {
  "docker.overview": overview,
  "docker.ps": ps,
  "docker.stats": stats,
  "docker.inspect": inspect,
  "docker.logs": (p) => ({ text: logText(findRec(p.id), Number(p.tail ?? 200)), truncated: false }),
  "docker.action": action,
  "docker.prune": prune,
  "docker.shell": () => { throw desktopOnly("A container shell"); },
  "docker.fixAccess": () => put(FIX_KEY, { state: "done", message: "Docker is running and your account has access." }),
  "docker.fixStatus": () => get(FIX_KEY, () => ({ state: "idle", message: "" })),
};
