"use client";
import { Button } from "@/components/Button";
import { chip } from "@/components/ui";
import type { Attendee, CalEventFull, CalendarInfo } from "@/lib/workspace";
import { addDays, eventColor, isDate, longDay, dayOf, timeText } from "./time";

const STATUS: Record<Attendee["status"], string> = { accepted: "Going", declined: "Declined", tentative: "Maybe", needsAction: "Awaiting reply" };
const RSVP = [["accepted", "Yes"], ["tentative", "Maybe"], ["declined", "No"]] as const;

/** The event card: when, where, video link, guests with their RSVP, and the actions. */
export function EventDetail({ e, cals, tz, onClose, onEdit, onDelete, onRespond }: {
  e: CalEventFull; cals: CalendarInfo[]; tz: string; onClose: () => void; onEdit: () => void; onDelete: () => void; onRespond: (r: "accepted" | "declined" | "tentative") => void;
}) {
  const cal = cals.find((c) => c.id === e.calendarId), canWrite = cal ? cal.canWrite : true;
  const a = dayOf(e.start, tz), b = isDate(e.end) ? addDays(e.end, -1) : dayOf(e.end, tz);
  const when = e.allDay ? (a === b ? longDay(a) : `${longDay(a)} – ${longDay(b)}`) : `${longDay(a)}${a === b ? "" : ` – ${longDay(b)}`} · ${timeText(e.start, tz)} – ${timeText(e.end, tz)}`;
  const mine = e.attendees.some((x) => x.self);
  return (
    <div className="fixed inset-0 z-40 grid place-items-center bg-black/60 p-3" onClick={onClose} onKeyDown={(k) => k.key === "Escape" && onClose()}>
      <section role="dialog" aria-label={e.title} className="glass max-h-[90vh] w-[min(460px,100%)] overflow-y-auto rounded-card p-5" onClick={(x) => x.stopPropagation()}>
        <div className="flex items-start gap-3">
          <span aria-hidden className="mt-1.5 h-4 w-4 shrink-0 rounded-[5px]" style={{ background: eventColor(e, cals) }} />
          <div className="min-w-0 flex-1">
            <h2 className="break-words text-[19px] font-bold leading-snug">{e.title}</h2>
            <p className="mt-1 text-[13px] text-muted">{when}</p>
            {e.recurring && <p className="text-[12px] text-muted">Repeating event</p>}
            {cal && <p className="text-[12px] text-muted">{cal.name}</p>}
          </div>
          <button type="button" aria-label="Close" onClick={onClose} className="text-[20px] leading-none text-muted hover:text-ink">×</button>
        </div>
        {e.location && <p className="mt-3 text-[14px]">{e.location}</p>}
        {e.meetLink && <a href={e.meetLink} target="_blank" rel="noreferrer" className="glass-accent mt-3 inline-block rounded-btn px-4 py-2 text-[14px] font-semibold">Join video call</a>}
        {e.description && <p className="mt-3 whitespace-pre-wrap break-words text-[13px] text-white/85">{e.description}</p>}
        {e.attendees.length > 0 && (
          <div className="mt-4">
            <h3 className="mb-1 text-[12px] font-semibold uppercase tracking-wide text-muted">Guests ({e.attendees.length})</h3>
            <ul className="grid gap-1">
              {e.attendees.map((x) => (
                <li key={x.email} className="flex items-center justify-between gap-2 text-[13px]">
                  <span className="min-w-0 truncate">{x.name || x.email}{x.organizer && <span className="ml-1 text-muted">(organiser)</span>}{x.self && <span className="ml-1 text-muted">(you)</span>}</span>
                  <span className={`shrink-0 text-[12px] ${x.status === "accepted" ? "text-ok" : x.status === "declined" ? "text-danger" : "text-muted"}`}>{STATUS[x.status]}</span>
                </li>
              ))}
            </ul>
          </div>
        )}
        {mine && (
          <div className="mt-4 flex flex-wrap items-center gap-1.5">
            <span className="mr-1 text-[12px] text-muted">Going?</span>
            {RSVP.map(([v, l]) => <button key={v} type="button" className={chip(e.myStatus === v)} onClick={() => onRespond(v)}>{l}</button>)}
          </div>
        )}
        <div className="mt-5 flex flex-wrap justify-end gap-2">
          {e.htmlLink && <a href={e.htmlLink} target="_blank" rel="noreferrer" className="metal-lite rounded-btn px-4 py-2 text-[13px]">Open online</a>}
          {canWrite && <Button onClick={onEdit}>Edit</Button>}
          {canWrite && <Button kind="danger" onClick={onDelete}>Delete</Button>}
        </div>
      </section>
    </div>
  );
}
