// Browser-side storage for the web edition: everything the demo "saves" lives in localStorage, seeded with mock data on first use.
import { ApiError } from "@/lib/bridge";

export type Handler = (payload: any) => unknown | Promise<unknown>;   // eslint-disable-line @typescript-eslint/no-explicit-any
export type Handlers = Record<string, Handler>;

const PREFIX = "nova.web.v1.";
const mem = new Map<string, unknown>();   // used when localStorage is unavailable (private mode)

/** Read a value; the first time, `seed()` creates it. Always returns a fresh copy, so callers may mutate it and `put` it back. */
export function get<T>(key: string, seed: () => T): T {
  try {
    const raw = localStorage.getItem(PREFIX + key);
    if (raw !== null) return JSON.parse(raw) as T;
  } catch { const m = mem.get(key); if (m !== undefined) return structuredClone(m) as T; }
  const v = seed();
  put(key, v);
  return structuredClone(v);
}
export function put<T>(key: string, value: T): T {
  try { localStorage.setItem(PREFIX + key, JSON.stringify(value)); } catch { mem.set(key, structuredClone(value)); }
  return value;
}
export const uid = () => Math.random().toString(36).slice(2, 10);
export const now = () => Math.floor(Date.now() / 1000);
/** The error a desktop-only action throws, shown to the visitor as a toast. */
export const desktopOnly = (what: string) => new ApiError(`${what} needs the NOVA desktop app — this web demo shows static data. Get the code with the Repo button.`);
export const fail = (msg: string) => new ApiError(msg);
