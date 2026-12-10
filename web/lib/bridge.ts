// Typed client for the Python bridge (QWebChannel). Every call is async and answered via a signal.
type Resp<T> = { ok: true; data: T } | { ok: false; error: string };
type RemoteBridge = {
  call: (id: number, method: string, payload: string) => void;
  result: { connect: (cb: (id: number, raw: string) => void) => void };
};
declare global {
  interface Window {
    qt?: { webChannelTransport: unknown };
    QWebChannel?: new (t: unknown, cb: (ch: { objects: { bridge: RemoteBridge } }) => void) => unknown;
  }
}

export class ApiError extends Error {}

const pending = new Map<number, (raw: string) => void>();
let nextId = 1;
let ready: Promise<RemoteBridge | null> | null = null;

function connect(): Promise<RemoteBridge | null> {
  ready ??= new Promise((resolve) => {
    if (typeof window === "undefined" || !window.qt?.webChannelTransport) return resolve(null);
    const s = document.createElement("script");
    s.src = "/vendor/qwebchannel.js";
    s.onload = () =>
      new window.QWebChannel!(window.qt!.webChannelTransport, (ch) => {
        ch.objects.bridge.result.connect((id, raw) => {
          pending.get(id)?.(raw);
          pending.delete(id);
        });
        resolve(ch.objects.bridge);
      });
    s.onerror = () => resolve(null);
    document.head.appendChild(s);
  });
  return ready;
}

const SLOW: Record<string, number> = { "vault.unlock": 200_000, "vault.create": 200_000, "vault.files.import": 3_600_000, "vault.files.export": 3_600_000, "auth.unlock": 60_000, "mail.connect": 200_000, "voice.enrol": 90_000 };   // key derivation, mounting and encrypting big files are slow; everything else answers fast

export async function api<T = unknown>(method: string, payload: object = {}): Promise<T> {
  // Web edition (NEXT_PUBLIC_WEB_EDITION=1 at build time): no Python engine, mock data answers instead.
  if (process.env.NEXT_PUBLIC_WEB_EDITION === "1") return (await import("./web")).webApi<T>(method, payload);
  const bridge = await connect();
  if (!bridge) throw new ApiError("NOVA backend not available. Start the app with ./start.sh");
  const id = nextId++;
  const raw = await new Promise<string>((resolve, reject) => {
    const timer = setTimeout(() => { pending.delete(id); reject(new ApiError("Backend did not answer in time")); }, SLOW[method] ?? 60_000);
    pending.set(id, (r) => { clearTimeout(timer); resolve(r); });
    bridge.call(id, method, JSON.stringify(payload));
  });
  const res = JSON.parse(raw) as Resp<T>;
  if (!res.ok) throw new ApiError(res.error);
  return res.data;
}
