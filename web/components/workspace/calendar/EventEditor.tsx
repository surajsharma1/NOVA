"use client";
import { useState } from "react";
import { Button } from "@/components/Button";
import { Label, areaCls, chip, inputCls } from "@/components/ui";
import { api } from "@/lib/bridge";
import { useNotify, useToast } from "@/lib/toast";
import type { AcctId, CalEventFull, CalEventInput, CalRepeat, CalendarInfo } from "@/lib/workspace";
import { EVENT_COLORS, addDays, hhmm, pad, zonedToMs } from "./time";

const REMIND = [[0, "At start"], [10, "10 min"], [30, "30 min"], [60, "1 hour"], [1440, "1 day"]] as const;
const FREQ = [["", "Does not repeat"], ["daily", "Daily"], ["weekly", "Weekly"], ["monthly", "Monthly"], ["yearly", "Yearly"]] as const;
const MAX_GUESTS_TEXT = 4000;
type Ends = "never" | "until" | "count";
type Form = {
  title: string; allDay: boolean; sd: string; st: string; ed: string; et: string; location: string; description: string; guests: string; reminders: number[]; colorId: string;
  calendarId: string; meet: boolean; freq: string; ends: Ends; until: string; count: number;
};
export type EditorSeed = { event?: CalEventFull; date: string; minutes: number };

const clock = (min: number) => `${pad(Math.floor(min / 60) % 24)}:${pad(min % 60)}`;
function initial(seed: EditorSeed, tz: string, calendarId: string): Form {
  const base = { title: "", location: "", description: "", guests: "", reminders: [] as number[], colorId: "", meet: false, freq: "", ends: "never" as Ends, until: "", count: 10, calendarId };
  const e = seed.event;
  if (!e) return { ...base, allDay: false, sd: seed.date, st: clock(seed.minutes), ed: seed.date, et: clock(Math.min(seed.minutes + 60, 1439)) };
  const guests = e.attendees.filter((a) => !a.self).map((a) => a.email).join(", ");
  const common = { ...base, title: e.title === "(no title)" ? "" : e.title, location: e.location, description: e.description, guests, reminders: e.reminders, colorId: e.colorId, calendarId: e.calendarId, meet: !!e.meetLink };
  if (e.allDay) return { ...common, allDay: true, sd: e.start, st: "09:00", ed: addDays(e.end, -1), et: "10:00" };
  const sd = new Date(Date.parse(e.start)), ed = new Date(Date.parse(e.end));
  const day = (d: Date) => new Date(d).toLocaleDateString("en-CA", { timeZone: tz });
  return { ...common, allDay: false, sd: day(sd), st: hhmm(e.start, tz), ed: day(ed), et: hhmm(e.end, tz) };
}
const parseGuests = (s: string) => s.split(/[\s,;]+/).map((x) => x.trim().toLowerCase()).filter(Boolean);
const sameList = (a: unknown[], b: unknown[]) => a.length === b.length && a.every((x, i) => x === b[i]);

/** Create or edit an event: title, times (all-day too), guests, reminders, repeat, video call, colour and calendar. */
export function EventEditor({ seed, provider, tz, cals, onClose, onSaved }: {
  seed: EditorSeed; provider: AcctId; tz: string; cals: CalendarInfo[]; onClose: () => void; onSaved: () => void;
}) {
  const toast = useToast(), notify = useNotify();
  const editing = seed.event, writable = cals.filter((c) => c.canWrite);
  const [f, setF] = useState(() => initial(seed, tz, editing?.calendarId ?? (writable.find((c) => c.primary) ?? writable[0])?.id ?? "primary"));
  const [scope, setScope] = useState<"this" | "all">("this"), [busy, setBusy] = useState(false);
  const set = <K extends keyof Form>(k: K, v: Form[K]) => setF((x) => ({ ...x, [k]: v }));
  const video = provider === "google" ? "Google Meet video call" : "Teams meeting";

  const payload = (): CalEventInput => {
    const start = f.allDay ? f.sd : new Date(zonedToMs(f.sd, f.st, tz)).toISOString();
    const end = f.allDay ? addDays(f.ed, 1) : new Date(zonedToMs(f.ed, f.et, tz)).toISOString();
    const repeat: CalRepeat | undefined = f.freq ? { freq: f.freq as CalRepeat["freq"], ...(f.ends === "until" && f.until ? { until: f.until } : {}), ...(f.ends === "count" ? { count: f.count } : {}) } : undefined;
    return { title: f.title, start, end, allDay: f.allDay, location: f.location, description: f.description, attendees: parseGuests(f.guests), reminders: f.reminders, colorId: f.colorId, calendarId: f.calendarId, timeZone: tz, meet: f.meet, repeat };
  };
  const save = async () => {
    const p = payload();
    if (!f.title.trim()) return toast("Give the event a title");
    if (!(p.allDay ? p.end > p.start : Date.parse(p.end) > Date.parse(p.start))) return toast("The event must end after it starts");
    setBusy(true);
    try {
      if (editing) {
        const old = { guests: editing.attendees.filter((a) => !a.self).map((a) => a.email), rem: editing.reminders };
        const { repeat: _r, meet, ...rest } = p;   // eslint-disable-line @typescript-eslint/no-unused-vars
        const body: Record<string, unknown> = { ...rest, provider, id: editing.id, scope: editing.recurring ? scope : "this" };
        if (sameList(p.attendees, old.guests)) delete body.attendees;
        if (sameList(p.reminders, old.rem)) delete body.reminders;
        if (meet && !editing.meetLink) body.meet = true;
        await api("cal.update", body);
        notify("Event updated");
      } else { await api("cal.create", { ...p, provider }); notify("Event added"); }
      onSaved();
    } catch (e) { toast(e); setBusy(false); }
  };

  return (
    <div className="fixed inset-0 z-40 grid place-items-center overflow-y-auto bg-black/60 p-3" onClick={onClose} onKeyDown={(e) => e.key === "Escape" && onClose()}>
      <section role="dialog" aria-label={editing ? "Edit event" : "New event"} className="glass my-auto grid w-[min(640px,100%)] gap-3 rounded-card p-4 sm:p-5" onClick={(e) => e.stopPropagation()}>
        <h2 className="text-[18px] font-bold">{editing ? "Edit event" : "New event"}</h2>
        <Label text="Title"><input className={inputCls} autoFocus value={f.title} maxLength={300} onChange={(e) => set("title", e.target.value)} /></Label>
        <label className="flex items-center gap-2 text-[13px]"><input type="checkbox" checked={f.allDay} onChange={(e) => set("allDay", e.target.checked)} /> All day</label>
        <div className="grid grid-cols-2 gap-3">
          <Label text="Starts"><input className={inputCls} type="date" value={f.sd} onChange={(e) => setF((x) => ({ ...x, sd: e.target.value, ed: x.ed < e.target.value ? e.target.value : x.ed }))} /></Label>
          {!f.allDay ? <Label text="Start time"><input className={inputCls} type="time" value={f.st} onChange={(e) => set("st", e.target.value)} /></Label> : <span />}
          <Label text="Ends"><input className={inputCls} type="date" value={f.ed} min={f.sd} onChange={(e) => set("ed", e.target.value)} /></Label>
          {!f.allDay ? <Label text="End time"><input className={inputCls} type="time" value={f.et} onChange={(e) => set("et", e.target.value)} /></Label> : <span />}
        </div>
        <p className="-mt-1 text-[11px] text-muted">Times are in {tz.replace("_", " ")}.</p>
        <Label text="Location"><input className={inputCls} value={f.location} maxLength={200} onChange={(e) => set("location", e.target.value)} /></Label>
        <Label text="Description"><textarea className={`${areaCls} min-h-[70px]`} value={f.description} maxLength={8000} onChange={(e) => set("description", e.target.value)} /></Label>
        <Label text="Guests (emails, comma separated)"><input className={inputCls} value={f.guests} maxLength={MAX_GUESTS_TEXT} placeholder="priya@example.com, sam@example.com" onChange={(e) => set("guests", e.target.value)} /></Label>
        <div>
          <span className="mb-1 block text-[12px] text-muted">Reminders</span>
          <div className="flex flex-wrap gap-1.5">
            {REMIND.map(([m, label]) => <button key={m} type="button" className={chip(f.reminders.includes(m))} onClick={() => set("reminders", f.reminders.includes(m) ? f.reminders.filter((x) => x !== m) : [...f.reminders, m].sort((a, b) => a - b))}>{label}</button>)}
          </div>
        </div>
        {!editing && (
          <div className="grid grid-cols-2 gap-3">
            <Label text="Repeat"><select className={inputCls} value={f.freq} onChange={(e) => set("freq", e.target.value)}>{FREQ.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select></Label>
            {f.freq ? (
              <Label text="Ends"><select className={inputCls} value={f.ends} onChange={(e) => set("ends", e.target.value as Ends)}><option value="never">Never</option><option value="until">On date</option><option value="count">After N times</option></select></Label>
            ) : <span />}
            {f.freq && f.ends === "until" && <Label text="Last day"><input className={inputCls} type="date" value={f.until} min={f.sd} onChange={(e) => set("until", e.target.value)} /></Label>}
            {f.freq && f.ends === "count" && <Label text="Times"><input className={inputCls} type="number" min={1} max={999} value={f.count} onChange={(e) => set("count", Math.min(999, Math.max(1, Number(e.target.value) || 1)))} /></Label>}
          </div>
        )}
        {(!editing || !editing.meetLink) && <label className="flex items-center gap-2 text-[13px]"><input type="checkbox" checked={f.meet} onChange={(e) => set("meet", e.target.checked)} /> Add {video}</label>}
        <div>
          <span className="mb-1 block text-[12px] text-muted">Colour</span>
          <div className="flex flex-wrap items-center gap-1.5">
            <button type="button" className={chip(f.colorId === "")} onClick={() => set("colorId", "")}>Calendar colour</button>
            {Object.entries(EVENT_COLORS).map(([id, c]) => (
              <button key={id} type="button" aria-label={`Colour ${id}`} aria-pressed={f.colorId === id} onClick={() => set("colorId", id)} style={{ background: c }}
                className={`h-6 w-6 rounded-full border-2 ${f.colorId === id ? "border-white" : "border-transparent"}`} />
            ))}
          </div>
        </div>
        {!editing && writable.length > 1 && (
          <Label text="Calendar"><select className={inputCls} value={f.calendarId} onChange={(e) => set("calendarId", e.target.value)}>{writable.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}</select></Label>
        )}
        {editing?.recurring && (
          <Label text="Apply changes to"><select className={inputCls} value={scope} onChange={(e) => setScope(e.target.value as "this" | "all")}><option value="this">This event</option><option value="all">All events in the series</option></select></Label>
        )}
        <div className="flex justify-end gap-2">
          <Button onClick={onClose}>Cancel</Button>
          <Button kind="primary" disabled={busy} onClick={() => void save()}>{editing ? "Save" : "Add to calendar"}</Button>
        </div>
      </section>
    </div>
  );
}
