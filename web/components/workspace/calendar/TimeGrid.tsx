"use client";
import { useEffect, useRef } from "react";
import type { CalEventFull, CalendarInfo } from "@/lib/workspace";
import type { DayMap } from "./MonthView";
import { addDays, hhmm, hourLabel, layoutDay, pillStyle, shortDay, timeText, todayIn, wall, zonedToMs } from "./time";

const HOUR = 48, DAY_MIN = 1440;

/** Week and Day views: an all-day row on top, then a 24 hour grid with overlapping events laid out side by side. */
export function TimeGrid({ days, byDay, tz, cals, onOpen, onCreate, onGoto }: {
  days: string[]; byDay: DayMap; tz: string; cals: CalendarInfo[]; onOpen: (e: CalEventFull) => void;
  onCreate: (k: string, minutes: number) => void; onGoto: (k: string) => void;
}) {
  const scroller = useRef<HTMLDivElement>(null);
  const today = todayIn(tz), n = days.length;
  useEffect(() => { if (scroller.current) scroller.current.scrollTop = 7 * HOUR - 4; }, [days[0], n]);   // eslint-disable-line react-hooks/exhaustive-deps
  const cols = { gridTemplateColumns: `48px repeat(${n}, minmax(0, 1fr))` };
  const now = wall(Date.now(), tz), nowTop = ((now.h * 60 + now.mi) / DAY_MIN) * HOUR * 24;

  return (
    <section className="glass overflow-hidden rounded-card" aria-label="Calendar time grid">
      <div className="overflow-x-auto">
        <div className={n > 1 ? "min-w-[680px]" : ""}>
          <div className="grid border-b border-white/10" style={cols}>
            <div />
            {days.map((k) => (
              <button key={k} type="button" onClick={() => onGoto(k)} className="py-2 text-center hover:bg-white/[0.06]">
                <span className="block text-[11px] uppercase tracking-[.12em] text-white/70">{shortDay(k).split(" ")[0]}</span>
                <span className={`mx-auto mt-0.5 grid h-8 w-8 place-items-center rounded-full text-[16px] font-semibold ${k === today ? "bg-accent text-white" : ""}`}>{Number(k.slice(8))}</span>
              </button>
            ))}
          </div>
          <div className="grid border-b border-white/10" style={cols}>
            <div className="py-1 pr-1 text-right text-[10px] text-muted">all-day</div>
            {days.map((k) => (
              <div key={k} className="grid min-h-[26px] content-start gap-[2px] border-l border-white/[0.07] p-[2px]">
                {(byDay.get(k) ?? []).filter((e) => e.allDay).map((e) => (
                  <button key={e.id} type="button" title={e.title} style={pillStyle(e, cals)} onClick={() => onOpen(e)} className="truncate rounded-[4px] px-1.5 text-left text-[11px] leading-[18px]">{e.title}</button>
                ))}
              </div>
            ))}
          </div>
          <div ref={scroller} className="max-h-[62vh] overflow-y-auto">
            <div className="relative grid" style={{ ...cols, height: HOUR * 24 }}>
              <div className="relative">
                {Array.from({ length: 23 }, (_, i) => <span key={i} className="absolute right-1 -translate-y-1/2 text-[10px] text-muted" style={{ top: (i + 1) * HOUR }}>{hourLabel(i + 1)}</span>)}
              </div>
              {days.map((k) => {
                const a0 = zonedToMs(k, "00:00", tz), b0 = zonedToMs(addDays(k, 1), "00:00", tz);
                const items = (byDay.get(k) ?? []).filter((e) => !e.allDay).map((e) => ({
                  e, a: Math.max(0, (Date.parse(e.start) - a0) / 6e4), b: Math.min(DAY_MIN, (Math.min(Date.parse(e.end), b0) - a0) / 6e4),
                }));
                return (
                  <div key={k} className="relative border-l border-white/[0.07]" style={{ backgroundImage: `repeating-linear-gradient(to bottom, transparent 0, transparent ${HOUR - 1}px, rgba(255,255,255,.07) ${HOUR - 1}px, rgba(255,255,255,.07) ${HOUR}px)` }}
                    onClick={(ev) => { const r = ev.currentTarget.getBoundingClientRect(); onCreate(k, Math.floor((ev.clientY - r.top) / HOUR * 2) * 30); }}>
                    {layoutDay(items).map((p) => (
                      <button key={p.e.id} type="button" title={`${timeText(p.e.start, tz)} ${p.e.title}`} style={{ ...pillStyle(p.e, cals), top: (p.top / 60) * HOUR, height: (p.height / 60) * HOUR - 1, left: `${(p.col / p.cols) * 100}%`, width: `calc(${100 / p.cols}% - 2px)` }}
                        onClick={(ev) => { ev.stopPropagation(); onOpen(p.e); }}
                        className="absolute overflow-hidden rounded-[6px] px-1.5 py-[2px] text-left text-[11px] leading-[14px] shadow-[inset_0_1px_0_rgba(255,255,255,.25)]">
                        <b className="block truncate">{p.e.title}</b>
                        {p.height >= 40 && <span className="block truncate opacity-85">{hhmm(p.e.start, tz)} – {hhmm(p.e.end, tz)}</span>}
                      </button>
                    ))}
                    {k === today && <span aria-hidden className="pointer-events-none absolute left-0 right-0 z-10 h-[2px] bg-danger" style={{ top: nowTop }} />}
                  </div>
                );
              })}
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}
