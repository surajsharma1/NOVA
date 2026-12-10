// Time-zone aware date helpers and colours for the calendar views. Day keys are "YYYY-MM-DD" strings in the chosen display zone.
import type { CalEventFull, CalendarInfo } from "@/lib/workspace";

export type View = "month" | "week" | "day" | "agenda";
export const pad = (n: number) => String(n).padStart(2, "0");
export const localZone = () => Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC";

const cache = new Map<string, Intl.DateTimeFormat>();
const formatter = (tz: string) => {
  let f = cache.get(tz);
  if (!f) { f = new Intl.DateTimeFormat("en-CA", { timeZone: tz, hourCycle: "h23", year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit" }); cache.set(tz, f); }
  return f;
};
export type Wall = { y: number; m: number; d: number; h: number; mi: number };
export function wall(ms: number, tz: string): Wall {
  const p: Record<string, number> = {};
  for (const x of formatter(tz).formatToParts(new Date(ms))) if (x.type !== "literal") p[x.type] = Number(x.value);
  return { y: p.year, m: p.month, d: p.day, h: p.hour % 24, mi: p.minute };
}
const asUtc = (w: Wall) => Date.UTC(w.y, w.m - 1, w.d, w.h, w.mi);
export const keyOf = (w: Pick<Wall, "y" | "m" | "d">) => `${w.y}-${pad(w.m)}-${pad(w.d)}`;
export const todayIn = (tz: string) => keyOf(wall(Date.now(), tz));

/** The instant (ms) at which the wall clock in `tz` reads `date` `time` (handles daylight saving). */
export function zonedToMs(date: string, time: string, tz: string): number {
  const [y, m, d] = date.split("-").map(Number), [h, mi] = time.split(":").map(Number);
  const guess = Date.UTC(y, m - 1, d, h, mi);
  const first = guess - (asUtc(wall(guess, tz)) - guess);
  return guess - (asUtc(wall(first, tz)) - first);
}
export const addDays = (key: string, n: number) => { const [y, m, d] = key.split("-").map(Number); return keyOf(wall(Date.UTC(y, m - 1, d + n, 12), "UTC")); };
/** 0 = Monday … 6 = Sunday */
export const weekdayOf = (key: string) => (new Date(`${key}T12:00:00Z`).getUTCDay() + 6) % 7;
export const mondayOf = (key: string) => addDays(key, -weekdayOf(key));
export const monthGrid = (key: string) => { const first = `${key.slice(0, 8)}01`; const s = mondayOf(first); return Array.from({ length: 42 }, (_, i) => addDays(s, i)); };
export const addMonths = (key: string, n: number) => { const [y, m] = key.split("-").map(Number); const t = y * 12 + (m - 1) + n; return `${Math.floor(t / 12)}-${pad((t % 12) + 1)}-01`; };

export const isDate = (iso: string) => iso.length === 10;
export const dayOf = (iso: string, tz: string) => (isDate(iso) ? iso : keyOf(wall(Date.parse(iso), tz)));
export const minuteOfDay = (iso: string, tz: string) => { const w = wall(Date.parse(iso), tz); return w.h * 60 + w.mi; };
export const timeText = (iso: string, tz: string) => (isDate(iso) ? "All day" : new Date(iso).toLocaleTimeString([], { timeZone: tz, hour: "numeric", minute: "2-digit" }));
export const hhmm = (iso: string, tz: string) => { const w = wall(Date.parse(iso), tz); return `${pad(w.h)}:${pad(w.mi)}`; };
export const longDay = (key: string) => new Date(`${key}T12:00:00Z`).toLocaleDateString([], { timeZone: "UTC", weekday: "long", day: "numeric", month: "long", year: "numeric" });
export const shortDay = (key: string) => new Date(`${key}T12:00:00Z`).toLocaleDateString([], { timeZone: "UTC", weekday: "short", day: "numeric", month: "short" });
export const monthTitle = (key: string) => new Date(`${key}T12:00:00Z`).toLocaleDateString([], { timeZone: "UTC", month: "long", year: "numeric" });
export const hourLabel = (h: number) => new Date(Date.UTC(2000, 0, 1, h)).toLocaleTimeString([], { timeZone: "UTC", hour: "numeric" });
export const zoneName = (tz: string) => { try { return new Intl.DateTimeFormat([], { timeZone: tz, timeZoneName: "short" }).formatToParts(new Date()).find((p) => p.type === "timeZoneName")?.value ?? tz; } catch { return tz; } };
export const zones = (): string[] => { const f = (Intl as unknown as { supportedValuesOf?: (k: string) => string[] }).supportedValuesOf; return f ? f("timeZone") : [localZone(), "UTC"]; };

/** Every day an event touches (an all-day end is exclusive; a timed event ending exactly at midnight stays on the earlier day). */
export function eventDays(e: CalEventFull, tz: string): string[] {
  const a = dayOf(e.start, tz);
  const b = isDate(e.end) ? addDays(e.end, -1) : dayOf(new Date(Date.parse(e.end) - 6e4).toISOString(), tz);
  const out = [a];
  for (let k = a, n = 0; k < b && n < 60; n++) { k = addDays(k, 1); out.push(k); }
  return out;
}

// Google's event colour palette (colorId 1-11), the same ids core/ws_calendar.py accepts.
export const EVENT_COLORS: Record<string, string> = { "1": "#7986cb", "2": "#33b679", "3": "#8e24aa", "4": "#e67c73", "5": "#f6bf26", "6": "#f4511e", "7": "#039be5", "8": "#616161", "9": "#3f51b5", "10": "#0b8043", "11": "#d50000" };
export const eventColor = (e: CalEventFull, cals: CalendarInfo[]) => EVENT_COLORS[e.colorId] ?? cals.find((c) => c.id === e.calendarId)?.color ?? cals.find((c) => c.primary)?.color ?? "#7c5cff";
/** Readable text colour on a given background. */
export const inkOn = (hex: string) => { const n = parseInt(hex.slice(1), 16); return (((n >> 16) & 255) * 299 + ((n >> 8) & 255) * 587 + (n & 255) * 114) / 1000 > 160 ? "#1b1b1f" : "#fff"; };
export const pillStyle = (e: CalEventFull, cals: CalendarInfo[]) => { const c = eventColor(e, cals); return { background: c, color: inkOn(c) }; };

export type Placed = { e: CalEventFull; top: number; height: number; col: number; cols: number };
/** Lay one day's timed events out in side-by-side columns where they overlap (minutes from midnight). */
export function layoutDay(items: { e: CalEventFull; a: number; b: number }[]): Placed[] {
  const sorted = [...items].sort((x, y) => x.a - y.a || y.b - x.b);
  const out: Placed[] = [];
  let cluster: Placed[] = [], ends: number[] = [], clusterEnd = -1;
  const flush = () => { cluster.forEach((p) => out.push({ ...p, cols: ends.length })); cluster = []; ends = []; };
  for (const it of sorted) {
    if (it.a >= clusterEnd) { flush(); clusterEnd = -1; }
    let col = ends.findIndex((end) => end <= it.a);
    if (col < 0) { col = ends.length; ends.push(it.b); } else ends[col] = it.b;
    clusterEnd = Math.max(clusterEnd, it.b);
    cluster.push({ e: it.e, top: it.a, height: Math.max(it.b - it.a, 22), col, cols: 1 });
  }
  flush();
  return out;
}
