"use client";
import type { CalEventFull, CalendarInfo } from "@/lib/workspace";
import { hhmm, monthTitle, pillStyle, shortDay, todayIn, type View } from "./time";

const WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
const MAX_PILLS = 3;
export type DayMap = Map<string, CalEventFull[]>;

export function MonthView({ days, month, byDay, tz, cals, sel, onSelect, onOpen, onCreate, onGoto }: {
  days: string[]; month: string; byDay: DayMap; tz: string; cals: CalendarInfo[]; sel: string;
  onSelect: (k: string) => void; onOpen: (e: CalEventFull) => void; onCreate: (k: string) => void; onGoto: (k: string, v: View) => void;
}) {
  const today = todayIn(tz);
  return (
    <section className="glass overflow-hidden rounded-card" aria-label={`${monthTitle(month)} calendar`}>
      <div className="grid grid-cols-7 border-b border-white/10 text-center text-[11px] font-semibold uppercase tracking-[.12em] text-white/70 sm:text-[12px]">
        {WEEKDAYS.map((w) => <div key={w} className="py-2">{w}</div>)}
      </div>
      <div className="grid grid-cols-7">
        {days.map((k, i) => {
          const list = byDay.get(k) ?? [], out = k.slice(0, 7) !== month.slice(0, 7), on = k === sel;
          return (
            <div key={k} role="button" tabIndex={0} onClick={() => onSelect(k)} onDoubleClick={() => onCreate(k)} onKeyDown={(e) => e.key === "Enter" && onSelect(k)}
              aria-label={`${shortDay(k)}, ${list.length} events`} aria-pressed={on}
              className={`min-h-[64px] cursor-pointer border-white/[0.07] p-1 transition-colors hover:bg-white/[0.08] sm:min-h-[96px] sm:p-1.5 ${i % 7 ? "border-l" : ""} ${i >= 7 ? "border-t" : ""} ${on ? "bg-accent/20" : ""} ${out ? "opacity-45" : ""}`}>
              <button type="button" onClick={(ev) => { ev.stopPropagation(); onGoto(k, "day"); }} aria-label={`Open ${shortDay(k)}`}
                className={`mb-1 grid h-6 w-6 place-items-center rounded-full text-[12px] font-semibold ${k === today ? "bg-accent text-white" : "text-white/90 hover:bg-white/15"}`}>{Number(k.slice(8))}</button>
              <div className="grid gap-[3px]">
                {list.slice(0, MAX_PILLS).map((e) => (
                  <button key={e.id + k} type="button" title={e.title} style={pillStyle(e, cals)} onClick={(ev) => { ev.stopPropagation(); onOpen(e); }}
                    className="truncate rounded-[5px] px-1 py-[1px] text-left text-[10.5px] leading-[16px] shadow-[inset_0_1px_0_rgba(255,255,255,.25)] sm:px-1.5 sm:text-[11px]">
                    {!e.allDay && <b className="mr-1 hidden font-semibold opacity-80 sm:inline">{hhmm(e.start, tz)}</b>}{e.title}
                  </button>
                ))}
                {list.length > MAX_PILLS && <button type="button" onClick={(ev) => { ev.stopPropagation(); onGoto(k, "day"); }} className="px-1 text-left text-[11px] text-white/70 hover:text-white">+{list.length - MAX_PILLS} more</button>}
              </div>
            </div>
          );
        })}
      </div>
    </section>
  );
}
