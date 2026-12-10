// Web-demo mock of the full calendar engine (core/ws_calendar.py): several calendars, recurring events, guests, Meet links, quick add, search, RSVP.
import type { Attendee, CalEventFull, CalendarInfo } from "@/lib/workspace";
import { fail, get, put, uid, type Handlers } from "../../store";

const DAY = 864e5, pad = (n: number) => String(n).padStart(2, "0");
const ymd = (d: Date) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
const at = (d: Date, hhmm: string) => { const [h, m] = hhmm.split(":").map(Number); return new Date(d.getFullYear(), d.getMonth(), d.getDate(), h, m); };
const dayStart = (off = 0) => { const t = new Date(); return new Date(t.getFullYear(), t.getMonth(), t.getDate() + off); };

type Rule = { freq: "daily" | "weekly" | "monthly" | "yearly"; interval?: number; days?: number[]; until?: string; count?: number };
/** A stored event: a master carries `rule`; `skip` lists occurrence days removed ("this event" deletes/edits). */
type Stored = Omit<CalEventFull, "recurring" | "recurringEventId"> & { rule?: Rule; skip: string[] };

const CALS: CalendarInfo[] = [
  { id: "primary", name: "Personal", color: "#7c5cff", primary: true, accessRole: "owner", timeZone: "", selected: true, canWrite: true },
  { id: "work", name: "Work", color: "#33b679", primary: false, accessRole: "owner", timeZone: "", selected: true, canWrite: true },
  { id: "team", name: "Hackathon team", color: "#039be5", primary: false, accessRole: "writer", timeZone: "", selected: true, canWrite: true },
  { id: "holidays", name: "Holidays", color: "#f6bf26", primary: false, accessRole: "reader", timeZone: "", selected: true, canWrite: false },
];
const ME: Attendee = { email: "you@nova.dev", name: "You", status: "accepted", self: true, organizer: false, optional: false };
const guest = (email: string, name: string, status: Attendee["status"]): Attendee => ({ email, name, status, self: false, organizer: false, optional: false });
const MEET = "https://meet.google.com/nov-ademo-xyz";

const base = (o: Partial<Stored> & Pick<Stored, "id" | "title" | "start" | "end" | "calendarId">): Stored => ({
  allDay: false, location: "", description: "", colorId: "", meetLink: "", htmlLink: "", attendees: [], myStatus: "", reminders: [], remindersDefault: true, organizer: "you@nova.dev",
  timeZone: "", status: "confirmed", skip: [], ...o,
});
const seed = (): Stored[] => {
  const t = (off: number, a: string, b: string) => ({ start: at(dayStart(off), a).toISOString(), end: at(dayStart(off), b).toISOString() });
  const mon = -((new Date().getDay() + 6) % 7);   // this week's Monday as an offset
  return [
    base({ id: "standup", title: "NOVA daily standup", calendarId: "work", location: "Google Meet", meetLink: MEET, ...t(mon - 56, "09:30", "09:45"), rule: { freq: "weekly", days: [0, 1, 2, 3, 4] },
      attendees: [{ ...ME, status: "accepted" }, guest("maya@nova.dev", "Maya", "accepted"), guest("arjun@nova.dev", "Arjun", "tentative")], myStatus: "accepted", reminders: [10] }),
    base({ id: "sync", title: "Design sync with Maya", calendarId: "work", colorId: "7", location: "Figma call", ...t(mon - 56 + 2, "11:00", "11:45"), rule: { freq: "weekly" } }),
    base({ id: "badminton", title: "Badminton", calendarId: "primary", location: "Indiranagar Sports Club", ...t(mon - 56 + 3, "19:00", "20:30"), rule: { freq: "weekly" }, colorId: "10" }),
    base({ id: "review", title: "Weekly review & demo", calendarId: "work", ...t(mon - 56 + 4, "16:00", "17:00"), rule: { freq: "weekly" } }),
    base({ id: "rent", title: "Rent due", calendarId: "primary", allDay: true, start: ymd(new Date(new Date().getFullYear(), new Date().getMonth(), 1)), end: ymd(new Date(new Date().getFullYear(), new Date().getMonth(), 2)), rule: { freq: "monthly" }, colorId: "11" }),
    base({ id: "coffee", title: "Coffee with Priya", calendarId: "primary", location: "Third Wave Coffee", ...t(-3, "16:00", "17:00") }),
    base({ id: "demo", title: "Hackathon: final demo prep", calendarId: "team", description: "Rehearse the 5 minute pitch and fix the last bugs.", ...t(0, "20:00", "21:30"), meetLink: MEET,
      attendees: [ME, guest("sam@nova.dev", "Sam", "accepted"), guest("lee@nova.dev", "Lee", "needsAction")], myStatus: "accepted" }),
    base({ id: "design", title: "Design review: assistant overlay", calendarId: "work", location: "Google Meet", meetLink: MEET, ...t(1, "15:30", "16:15"), attendees: [{ ...ME, status: "needsAction" }, guest("maya@nova.dev", "Maya", "accepted")], myStatus: "needsAction" }),
    base({ id: "dinner", title: "Dinner with parents", calendarId: "primary", location: "Home", ...t(2, "20:00", "22:00") }),
    base({ id: "deadline", title: "Hackathon submission deadline", calendarId: "team", colorId: "6", ...t(4, "18:00", "18:30") }),
    base({ id: "flight", title: "Flight BLR - DEL", calendarId: "primary", location: "Terminal 2", ...t(6, "07:10", "09:55"), colorId: "9" }),
    base({ id: "conf", title: "AI Engineers Meetup", calendarId: "primary", location: "Bengaluru International Centre", ...t(9, "10:00", "17:00") }),
    base({ id: "trip", title: "Friends' trip to Coorg", calendarId: "primary", allDay: true, start: ymd(dayStart(26)), end: ymd(dayStart(29)), colorId: "2" }),
    base({ id: "hol", title: "Public holiday", calendarId: "holidays", allDay: true, start: ymd(dayStart(12)), end: ymd(dayStart(13)) }),
  ];
};
const KEY = "desk.ws.cal.events";
const all = () => get<Stored[]>(KEY, seed);
const save = (rows: Stored[]) => put(KEY, rows);
const instanceId = (master: string, key: string) => `${master}_${key.replace(/-/g, "")}`;

/** The days a master occurs on within [from, to] (local day keys). */
function occurrences(m: Stored, from: Date, to: Date): string[] {
  const first = new Date(m.allDay ? `${m.start}T00:00:00` : m.start), rule = m.rule!;
  const origin = new Date(first.getFullYear(), first.getMonth(), first.getDate()), until = rule.until ? new Date(`${rule.until}T23:59:59`) : null;
  const out: string[] = [];
  let n = 0;
  for (let d = new Date(origin); d <= to && n < 2000; d = new Date(d.getFullYear(), d.getMonth(), d.getDate() + 1)) {
    const diff = Math.round((+d - +origin) / DAY), step = rule.interval ?? 1;
    const hit = rule.freq === "daily" ? diff % step === 0
      : rule.freq === "weekly" ? (rule.days ? rule.days.includes((d.getDay() + 6) % 7) && Math.floor(diff / 7) % step === 0 : diff % (7 * step) === 0)
      : rule.freq === "monthly" ? d.getDate() === origin.getDate() && ((d.getFullYear() - origin.getFullYear()) * 12 + d.getMonth() - origin.getMonth()) % step === 0
      : d.getDate() === origin.getDate() && d.getMonth() === origin.getMonth() && (d.getFullYear() - origin.getFullYear()) % step === 0;
    if (!hit) continue;
    n++;
    if (rule.count && n > rule.count) break;
    if (until && d > until) break;
    if (d >= new Date(from.getFullYear(), from.getMonth(), from.getDate() - 1)) out.push(ymd(d));
  }
  return out;
}
const shape = (s: Stored): CalEventFull => { const { rule, skip, ...rest } = s; void skip; return { ...rest, recurring: !!rule, recurringEventId: "" }; };
function expand(s: Stored, from: Date, to: Date): CalEventFull[] {
  if (!s.rule) return [shape(s)];
  const startDay = new Date(s.allDay ? `${s.start}T00:00:00` : s.start), len = +new Date(s.allDay ? `${s.end}T00:00:00` : s.end) - +startDay;
  return occurrences(s, from, to).filter((k) => !s.skip.includes(k)).map((k) => {
    const a = s.allDay ? new Date(`${k}T00:00:00`) : at(new Date(`${k}T00:00:00`), `${pad(startDay.getHours())}:${pad(startDay.getMinutes())}`);
    const b = new Date(+a + len);
    return { ...shape({ ...s, rule: undefined }), id: instanceId(s.id, k), recurring: true, recurringEventId: s.id, start: s.allDay ? ymd(a) : a.toISOString(), end: s.allDay ? ymd(b) : b.toISOString() };
  });
}
const overlaps = (e: CalEventFull, from: Date, to: Date) => new Date(e.allDay ? `${e.start}T00:00:00` : e.start) < to && new Date(e.allDay ? `${e.end}T00:00:00` : e.end) > from;
const byStart = (a: CalEventFull, b: CalEventFull) => a.start.slice(0, 10).localeCompare(b.start.slice(0, 10)) || Number(b.allDay) - Number(a.allDay) || a.start.localeCompare(b.start);

const emails = (v: unknown): string[] => {
  const list = Array.isArray(v) ? v.map((x) => String(typeof x === "object" && x ? (x as { email?: string }).email : x).trim().toLowerCase()) : [];
  list.forEach((e) => { if (!/^[^@\s]+@[^@\s]+\.[^@\s]{2,}$/.test(e)) throw fail(`'${e.slice(0, 60)}' isn't a valid email address`); });
  return [...new Set(list)];
};
const wantCals = (p: { calendarIds?: string[] }) => (Array.isArray(p.calendarIds) && p.calendarIds.length ? p.calendarIds : ["primary"]);
const range = (p: { start: string; end: string }) => {
  const a = new Date(p.start), b = new Date(p.end);
  if (!(a < b) || +b - +a > 400 * DAY) throw fail("Choose a shorter, valid date range");
  return [a, b] as const;
};
/** Find a stored master or plain event for an id (an instance id resolves to its master). */
function locate(id: string) {
  const rows = all(), direct = rows.find((r) => r.id === id);
  if (direct) return { rows, row: direct, day: "" };
  const m = /^(.+)_(\d{8})$/.exec(id), row = m && rows.find((r) => r.id === m[1]);
  if (!row || !m) throw fail("That event isn't there any more");
  return { rows, row, day: `${m[2].slice(0, 4)}-${m[2].slice(4, 6)}-${m[2].slice(6)}` };
}
const stamp = (p: { allDay?: boolean; start: string; end?: string }) => {
  if (p.allDay) return { start: p.start.slice(0, 10), end: (p.end ?? "").slice(0, 10) || ymd(new Date(+new Date(`${p.start.slice(0, 10)}T00:00:00`) + DAY)) };
  const a = new Date(p.start), b = new Date(p.end ?? "");
  if (isNaN(+a) || isNaN(+b) || !(a < b)) throw fail("The event must end after it starts");
  return { start: a.toISOString(), end: b.toISOString() };
};

/** A tiny quick-add: "<title> [today|tomorrow|<weekday>] [1pm|13:30]". */
function parseQuick(text: string) {
  let rest = text.trim(), day = dayStart(0), hour = 9, minute = 0, timed = false;
  const t = /\b(\d{1,2})(?::(\d{2}))?\s*(am|pm)\b|\b(\d{1,2}):(\d{2})\b/i.exec(rest);
  if (t) { timed = true; hour = Number(t[1] ?? t[4]); minute = Number(t[2] ?? t[5] ?? 0); if (/pm/i.test(t[3] ?? "") && hour < 12) hour += 12; if (/am/i.test(t[3] ?? "") && hour === 12) hour = 0; rest = rest.replace(t[0], ""); }
  const names = ["sunday", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday"];
  const w = new RegExp(`\\b(today|tomorrow|${names.join("|")})\\b`, "i").exec(rest);
  if (w) {
    const word = w[1].toLowerCase();
    day = dayStart(word === "tomorrow" ? 1 : word === "today" ? 0 : ((names.indexOf(word) - new Date().getDay() + 7) % 7) || 7);
    rest = rest.replace(w[0], "");
  }
  const title = rest.replace(/\b(on|at)\b\s*$/i, "").replace(/\s+/g, " ").trim();
  return { title: title || "Event", day, hour, minute, timed };
}

export const handlers: Handlers = {
  "cal.calendars": (p: { provider?: string }) => (p.provider === "microsoft" ? [{ ...CALS[0], id: "primary", name: "Calendar", color: "#0078d4" }] : CALS),
  "cal.list": (p: { provider?: string; start: string; end: string; calendarIds?: string[] }) => {
    if (p.provider === "microsoft") return [];
    const [from, to] = range(p), want = new Set(wantCals(p));
    return all().filter((s) => want.has(s.calendarId)).flatMap((s) => expand(s, from, to)).filter((e) => overlaps(e, from, to)).sort(byStart);
  },
  "cal.get": (p: { id: string }) => {
    const { row, day } = locate(p.id);
    return day ? (expand(row, new Date(`${day}T00:00:00`), new Date(`${day}T23:59:59`)).find((e) => e.id === p.id) ?? shape(row)) : shape(row);
  },
  "cal.create": (p: Partial<CalEventFull> & { title: string; start: string; end: string; calendarId?: string; meet?: boolean; repeat?: Rule; attendees?: string[]; reminders?: number[] }) => {
    const title = String(p.title ?? "").replace(/\s+/g, " ").trim();
    if (!title) throw fail("Give the event a title.");
    const times = stamp(p), guests = emails(p.attendees);
    const row = base({ id: `u-${uid()}`, title, calendarId: p.calendarId || "primary", ...times, allDay: !!p.allDay, location: String(p.location ?? "").slice(0, 200), description: String(p.description ?? "").slice(0, 8000),
      colorId: p.colorId ?? "", meetLink: p.meet ? `https://meet.google.com/${uid().slice(0, 3)}-${uid().slice(0, 4)}-${uid().slice(0, 3)}` : "", reminders: p.reminders ?? [], remindersDefault: p.reminders === undefined,
      attendees: guests.length ? [ME, ...guests.map((e) => guest(e, e.split("@")[0], "needsAction"))] : [], myStatus: guests.length ? "accepted" : "", rule: p.repeat });
    save([...all(), row]);
    return shape(row);
  },
  "cal.update": (p: Partial<CalEventFull> & { id: string; scope?: "this" | "all"; meet?: boolean; attendees?: string[] }) => {
    const { rows, row, day } = locate(p.id);
    const patch: Partial<Stored> = {};
    if (p.title !== undefined) { const t = String(p.title).replace(/\s+/g, " ").trim(); if (!t) throw fail("Give the event a title."); patch.title = t; }
    for (const k of ["location", "description", "colorId", "reminders"] as const) if (p[k] !== undefined) (patch as Record<string, unknown>)[k] = p[k];
    if (p.attendees !== undefined) { const g = emails(p.attendees); patch.attendees = g.length ? [ME, ...g.map((e) => row.attendees.find((a) => a.email === e) ?? guest(e, e.split("@")[0], "needsAction"))] : []; }
    if (p.meet && !row.meetLink) patch.meetLink = MEET;
    if (p.start !== undefined) {
      const t = stamp({ allDay: p.allDay, start: p.start, end: p.end });
      if (day && p.scope === "all") {   // move the whole series by the same offset
        const was = expand(row, new Date(`${day}T00:00:00`), new Date(`${day}T23:59:59`))[0], shift = new Date(t.start).getTime() - new Date(was.allDay ? `${was.start}T00:00:00` : was.start).getTime();
        const ms = new Date(row.allDay ? `${row.start}T00:00:00` : row.start).getTime() + shift, len = new Date(t.end).getTime() - new Date(t.start).getTime();
        Object.assign(patch, p.allDay ? { start: ymd(new Date(ms)), end: ymd(new Date(ms + len)) } : { start: new Date(ms).toISOString(), end: new Date(ms + len).toISOString() }, { allDay: !!p.allDay });
      } else Object.assign(patch, t, { allDay: !!p.allDay });
    }
    if (day && p.scope !== "all") {   // edit one occurrence: detach it from the series
      const one = base({ ...shape(row), ...patch, id: `u-${uid()}`, skip: [] } as Stored);
      save([...rows.map((r) => (r.id === row.id ? { ...r, skip: [...r.skip, day] } : r)), one]);
      return shape(one);
    }
    const next = { ...row, ...patch };
    save(rows.map((r) => (r.id === row.id ? next : r)));
    return shape(next);
  },
  "cal.delete": (p: { id: string; scope?: "this" | "all" }) => {
    const { rows, row, day } = locate(p.id);
    save(day && p.scope !== "all" ? rows.map((r) => (r.id === row.id ? { ...r, skip: [...r.skip, day] } : r)) : rows.filter((r) => r.id !== row.id));
    return {};
  },
  "cal.quickAdd": (p: { text: string; provider?: string }) => {
    if (p.provider === "microsoft") throw fail("Quick add works with Google Calendar");
    const q = parseQuick(String(p.text ?? ""));
    const a = new Date(q.day.getFullYear(), q.day.getMonth(), q.day.getDate(), q.hour, q.minute);
    const row = base({ id: `u-${uid()}`, title: q.title, calendarId: "primary", allDay: !q.timed, start: q.timed ? a.toISOString() : ymd(a), end: q.timed ? new Date(+a + 36e5).toISOString() : ymd(new Date(+a + DAY)) });
    save([...all(), row]);
    return shape(row);
  },
  "cal.search": (p: { query: string; calendarIds?: string[] }) => {
    const q = String(p.query ?? "").trim().toLowerCase();
    if (!q) throw fail("Type something to search for");
    const want = new Set(wantCals(p)), from = dayStart(-90), to = dayStart(365);
    return all().filter((s) => want.has(s.calendarId)).flatMap((s) => expand(s, from, to))
      .filter((e) => `${e.title} ${e.location} ${e.description} ${e.attendees.map((a) => a.email).join(" ")}`.toLowerCase().includes(q)).sort(byStart).slice(0, 100);
  },
  "cal.respond": (p: { id: string; response: "accepted" | "declined" | "tentative" }) => {
    if (!["accepted", "declined", "tentative"].includes(p.response)) throw fail("Choose yes, maybe or no");
    const { rows, row } = locate(p.id);
    if (!row.attendees.some((a) => a.self)) throw fail("You're not on this event's guest list");
    const next = { ...row, myStatus: p.response, attendees: row.attendees.map((a) => (a.self ? { ...a, status: p.response } : a)) };
    save(rows.map((r) => (r.id === row.id ? next : r)));
    return shape(next);
  },
};
