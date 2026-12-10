"use client";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Button } from "@/components/Button";
import { Empty, chip, inputCls } from "@/components/ui";
import { api } from "@/lib/bridge";
import { useNotify, useToast } from "@/lib/toast";
import type { AcctId, CalEventFull, CalendarInfo } from "@/lib/workspace";
import { AgendaView } from "./calendar/AgendaView";
import { DeleteDialog } from "./calendar/DeleteDialog";
import { EventDetail } from "./calendar/EventDetail";
import { EventEditor, type EditorSeed } from "./calendar/EventEditor";
import { MonthView, type DayMap } from "./calendar/MonthView";
import { Sidebar } from "./calendar/Sidebar";
import { TimeGrid } from "./calendar/TimeGrid";
import { addDays, addMonths, eventDays, localZone, longDay, mondayOf, monthGrid, monthTitle, shortDay, todayIn, zonedToMs, type View } from "./calendar/time";

const VIEWS: [View, string][] = [["month", "Month"], ["week", "Week"], ["day", "Day"], ["agenda", "Agenda"]];
const AGENDA_DAYS = 30;
const store = {
  get: (k: string) => { try { return localStorage.getItem(`nova.cal.${k}`); } catch { return null; } },
  set: (k: string, v: string) => { try { localStorage.setItem(`nova.cal.${k}`, v); } catch { /* private mode: not remembered */ } },
};

/** The visible days of a view and its title. */
function range(view: View, anchor: string): { days: string[]; title: string } {
  if (view === "month") return { days: monthGrid(anchor), title: monthTitle(anchor) };
  if (view === "week") { const m = mondayOf(anchor); return { days: Array.from({ length: 7 }, (_, i) => addDays(m, i)), title: `${shortDay(m)} – ${shortDay(addDays(m, 6))}` }; }
  if (view === "day") return { days: [anchor], title: longDay(anchor) };
  return { days: Array.from({ length: AGENDA_DAYS }, (_, i) => addDays(anchor, i)), title: `Next ${AGENDA_DAYS} days from ${shortDay(anchor)}` };
}

export function CalendarTab({ provider }: { provider: AcctId }) {
  const toast = useToast(), notify = useNotify();
  const [view, setView] = useState<View>("month");
  const [tz, setTz] = useState("UTC");
  const [anchor, setAnchor] = useState(() => todayIn(localZone()));
  const [cals, setCals] = useState<CalendarInfo[]>([]);
  const [hidden, setHidden] = useState<ReadonlySet<string>>(new Set());
  const [events, setEvents] = useState<CalEventFull[] | null>(null);
  const [sel, setSel] = useState(anchor);
  const [open, setOpen] = useState<CalEventFull | null>(null), [editor, setEditor] = useState<EditorSeed | null>(null), [del, setDel] = useState<CalEventFull | null>(null);
  const [query, setQuery] = useState(""), [results, setResults] = useState<CalEventFull[] | null>(null), [quick, setQuick] = useState("");
  const searchRef = useRef<HTMLInputElement>(null), seq = useRef(0);

  useEffect(() => {   // remembered preferences (read after mount so the static page and the first render agree)
    const z = store.get("tz") || localZone(), v = store.get("view") as View | null;
    setTz(z); if (v && VIEWS.some(([x]) => x === v)) setView(v);
    setAnchor(todayIn(z)); setSel(todayIn(z));
  }, []);
  useEffect(() => {
    setCals([]); setEvents(null); setResults(null);
    try { setHidden(new Set(JSON.parse(store.get(`hidden.${provider}`) ?? "[]"))); } catch { setHidden(new Set()); }
    api<CalendarInfo[]>("cal.calendars", { provider }).then(setCals).catch((e) => { toast(e); setCals([{ id: "primary", name: "Calendar", color: "#7c5cff", primary: true, accessRole: "owner", timeZone: "", selected: true, canWrite: true }]); });
  }, [provider, toast]);

  const { days, title } = useMemo(() => range(view, anchor), [view, anchor]);
  const visible = useMemo(() => cals.filter((c) => !hidden.has(c.id)).map((c) => c.id), [cals, hidden]);
  const load = useCallback(() => {
    if (!cals.length) return Promise.resolve();
    if (!visible.length) { setEvents([]); return Promise.resolve(); }
    const n = ++seq.current;
    const start = new Date(zonedToMs(days[0], "00:00", tz)).toISOString(), end = new Date(zonedToMs(addDays(days[days.length - 1], 1), "00:00", tz)).toISOString();
    return api<CalEventFull[]>("cal.list", { provider, start, end, calendarIds: visible })
      .then((r) => { if (n === seq.current) setEvents(r); }).catch((e) => { if (n === seq.current) { setEvents([]); toast(e); } });
  }, [provider, days, tz, cals, visible, toast]);
  useEffect(() => { setEvents(null); void load(); }, [load]);

  const byDay = useMemo<DayMap>(() => {
    const m: DayMap = new Map();
    events?.forEach((e) => eventDays(e, tz).forEach((k) => m.set(k, [...(m.get(k) ?? []), e])));
    m.forEach((l) => l.sort((a, b) => Number(b.allDay) - Number(a.allDay) || a.start.localeCompare(b.start)));
    return m;
  }, [events, tz]);

  const go = (v: View, a?: string) => { setView(v); store.set("view", v); if (a) { setAnchor(a); setSel(a); } };
  const shift = useCallback((n: number) => {
    setAnchor((a) => (view === "month" ? addMonths(a, n) : view === "week" ? addDays(a, 7 * n) : addDays(a, (view === "agenda" ? AGENDA_DAYS : 1) * n)));
  }, [view]);
  const today = () => { const t = todayIn(tz); setAnchor(t); setSel(t); };
  const toggle = (id: string) => setHidden((h) => { const n = new Set(h); if (n.has(id)) n.delete(id); else n.add(id); store.set(`hidden.${provider}`, JSON.stringify([...n])); return n; });
  const changeTz = (z: string) => { setTz(z); store.set("tz", z); };
  const newAt = (date: string, minutes = 9 * 60) => setEditor({ date, minutes });

  useEffect(() => {   // keyboard shortcuts: m/w/d/a views, t today, arrows move, n new, / search
    const onKey = (e: KeyboardEvent) => {
      const t = e.target as HTMLElement;
      if (e.metaKey || e.ctrlKey || e.altKey || /^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName) || t.isContentEditable || open || editor || del) return;
      const k = e.key.toLowerCase();
      const v = ({ m: "month", w: "week", d: "day", a: "agenda" } as Record<string, View>)[k];
      if (v) go(v); else if (k === "t") today(); else if (e.key === "ArrowLeft") shift(-1); else if (e.key === "ArrowRight") shift(1);
      else if (k === "n") newAt(sel); else if (k === "/") { e.preventDefault(); searchRef.current?.focus(); } else return;
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  });   // eslint-disable-line react-hooks/exhaustive-deps

  const runSearch = async () => {
    if (!query.trim()) { setResults(null); return; }
    try { setResults(await api<CalEventFull[]>("cal.search", { provider, query: query.trim(), calendarIds: visible })); } catch (e) { toast(e); }
  };
  const runQuick = async () => {
    if (!quick.trim()) return;
    try { const e = await api<CalEventFull>("cal.quickAdd", { provider, text: quick.trim() }); setQuick(""); notify(`Added "${e.title}"`); await load(); } catch (e) { toast(e); }
  };
  const remove = async (scope: "this" | "all") => {
    if (!del) return;
    const d = del; setDel(null); setOpen(null);
    try { await api("cal.delete", { provider, id: d.id, calendarId: d.calendarId, scope }); notify("Event deleted"); await load(); if (results) void runSearch(); } catch (e) { toast(e); }
  };
  const respond = async (r: "accepted" | "declined" | "tentative") => {
    if (!open) return;
    try { const e = await api<CalEventFull>("cal.respond", { provider, id: open.id, calendarId: open.calendarId, response: r }); setOpen({ ...open, myStatus: r, attendees: e.attendees ?? open.attendees }); notify("Reply sent"); await load(); } catch (e) { toast(e); }
  };
  const saved = () => { setEditor(null); setOpen(null); void load(); if (results) void runSearch(); };
  const agendaEvents = useMemo(() => (events ?? []).filter((e) => eventDays(e, tz).some((k) => days.includes(k))), [events, days, tz]);

  return (
    <div className="grid gap-4">
      <div className="flex flex-wrap items-center gap-2">
        <Button aria-label="Previous" onClick={() => shift(-1)}>‹</Button>
        <Button aria-label="Next" onClick={() => shift(1)}>›</Button>
        <Button onClick={today}>Today</Button>
        <h2 className="min-w-[160px] flex-1 text-[18px] font-semibold sm:text-[20px]">{title}</h2>
        <div role="tablist" aria-label="Calendar view" className="flex gap-1">
          {VIEWS.map(([v, l]) => <button key={v} role="tab" aria-selected={view === v} className={chip(view === v)} onClick={() => go(v)}>{l}</button>)}
        </div>
        <Button kind="primary" onClick={() => newAt(sel)}>New event</Button>
      </div>
      <div className="flex flex-wrap gap-2">
        <form className="flex min-w-[220px] flex-1 gap-2" onSubmit={(e) => { e.preventDefault(); void runSearch(); }}>
          <input ref={searchRef} className={`${inputCls} !h-9`} type="search" placeholder="Search events ( / )" aria-label="Search events" value={query} onChange={(e) => { setQuery(e.target.value); if (!e.target.value) setResults(null); }} />
        </form>
        {provider === "google" && (
          <form className="flex min-w-[260px] flex-[2] gap-2" onSubmit={(e) => { e.preventDefault(); void runQuick(); }}>
            <input className={`${inputCls} !h-9`} placeholder="Quick add: Lunch with Priya tomorrow 1pm" aria-label="Quick add event" value={quick} maxLength={500} onChange={(e) => setQuick(e.target.value)} />
            <Button type="submit" disabled={!quick.trim()}>Add</Button>
          </form>
        )}
      </div>

      <div className="grid gap-4 lg:grid-cols-[210px_minmax(0,1fr)]">
        <Sidebar cals={cals} hidden={hidden} onToggle={toggle} onGoto={(k) => go(view, k)} tz={tz} onTz={changeTz} />
        <div className="min-w-0" aria-live="polite">
          {results ? (
            <div className="grid gap-3">
              <div className="flex items-center gap-2"><h3 className="flex-1 text-[14px] font-semibold">Results for “{query}”</h3><Button onClick={() => { setResults(null); setQuery(""); }}>Clear</Button></div>
              <AgendaView events={results} tz={tz} cals={cals} onOpen={setOpen} empty="No events match that search" />
            </div>
          ) : events === null ? <Empty className="!min-h-[30vh]">Loading…</Empty>
            : view === "month" ? (
              <div className="grid gap-4">
                <MonthView days={days} month={anchor} byDay={byDay} tz={tz} cals={cals} sel={sel} onSelect={setSel} onOpen={setOpen} onCreate={newAt} onGoto={(k, v) => go(v, k)} />
                <section>
                  <h3 className="mb-1 text-[13px] font-semibold text-white/80">{longDay(sel)}</h3>
                  <AgendaView events={byDay.get(sel) ?? []} tz={tz} cals={cals} onOpen={setOpen} empty="Nothing scheduled — double-click a day to add an event" />
                </section>
              </div>
            ) : view === "agenda" ? <AgendaView events={agendaEvents} tz={tz} cals={cals} onOpen={setOpen} empty="Nothing scheduled in this period" />
              : <TimeGrid days={days} byDay={byDay} tz={tz} cals={cals} onOpen={setOpen} onCreate={newAt} onGoto={(k) => go("day", k)} />}
        </div>
      </div>

      {open && !editor && <EventDetail e={open} cals={cals} tz={tz} onClose={() => setOpen(null)} onEdit={() => setEditor({ event: open, date: anchor, minutes: 540 })} onDelete={() => setDel(open)} onRespond={(r) => void respond(r)} />}
      {editor && <EventEditor seed={editor} provider={provider} tz={tz} cals={cals} onClose={() => setEditor(null)} onSaved={saved} />}
      <DeleteDialog event={del} onCancel={() => setDel(null)} onDelete={(s) => void remove(s)} />
    </div>
  );
}
