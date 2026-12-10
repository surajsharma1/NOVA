"use client";
import { Empty, itemCls } from "@/components/ui";
import type { CalEventFull, CalendarInfo } from "@/lib/workspace";
import { dayOf, eventColor, longDay, timeText, todayIn } from "./time";

/** Events grouped by day as a list: the Agenda view and the search results. */
export function AgendaView({ events, tz, cals, onOpen, empty }: { events: CalEventFull[]; tz: string; cals: CalendarInfo[]; onOpen: (e: CalEventFull) => void; empty: string }) {
  if (!events.length) return <Empty className="!min-h-[16vh]">{empty}</Empty>;
  const groups = new Map<string, CalEventFull[]>();
  events.forEach((e) => { const k = dayOf(e.start, tz); groups.set(k, [...(groups.get(k) ?? []), e]); });
  const today = todayIn(tz);
  return (
    <div className="grid gap-4">
      {[...groups].map(([k, list]) => (
        <section key={k}>
          <h3 className={`mb-1 text-[13px] font-semibold ${k === today ? "text-accent" : "text-white/80"}`}>{longDay(k)}{k === today && " · Today"}</h3>
          <ul className="grid gap-1">
            {list.map((e) => (
              <li key={e.id + k}>
                <button type="button" onClick={() => onOpen(e)} className={`${itemCls} w-full text-left hover:bg-white/[0.14]`}>
                  <span aria-hidden className="h-8 w-1.5 shrink-0 rounded-full" style={{ background: eventColor(e, cals) }} />
                  <span className="w-[96px] shrink-0 text-[12px] text-muted">{timeText(e.start, tz)}{e.allDay ? "" : ` – ${timeText(e.end, tz)}`}</span>
                  <span className="min-w-0 flex-1 truncate">{e.title}{e.location && <span className="ml-2 text-[12px] text-muted">{e.location}</span>}</span>
                  {e.meetLink && <span className="shrink-0 text-[12px] text-accent">Video</span>}
                </button>
              </li>
            ))}
          </ul>
        </section>
      ))}
    </div>
  );
}
