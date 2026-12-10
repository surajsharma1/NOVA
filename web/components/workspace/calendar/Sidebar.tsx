"use client";
import { inputCls } from "@/components/ui";
import type { CalendarInfo } from "@/lib/workspace";
import { localZone, zones } from "./time";

/** Calendar list with show/hide checkboxes and colours, Go to date, and the display time zone. */
export function Sidebar({ cals, hidden, onToggle, onGoto, tz, onTz }: {
  cals: CalendarInfo[]; hidden: ReadonlySet<string>; onToggle: (id: string) => void; onGoto: (k: string) => void; tz: string; onTz: (z: string) => void;
}) {
  const list = zones(), local = localZone();
  return (
    <aside className="glass grid content-start gap-4 rounded-card p-3" aria-label="Calendars">
      <div>
        <h3 className="mb-1.5 text-[12px] font-semibold uppercase tracking-wide text-muted">My calendars</h3>
        <ul className="flex flex-wrap gap-x-4 gap-y-1.5 lg:grid">
          {cals.map((c) => (
            <li key={c.id}>
              <label className="flex cursor-pointer items-center gap-2 text-[13px]">
                <input type="checkbox" checked={!hidden.has(c.id)} onChange={() => onToggle(c.id)} style={{ accentColor: c.color }} />
                <span aria-hidden className="h-2.5 w-2.5 shrink-0 rounded-full" style={{ background: c.color }} />
                <span className="min-w-0 truncate">{c.name}</span>
              </label>
            </li>
          ))}
        </ul>
      </div>
      <label className="block"><span className="mb-1 block text-[12px] text-muted">Go to date</span><input className={`${inputCls} !h-9`} type="date" onChange={(e) => e.target.value && onGoto(e.target.value)} /></label>
      <label className="block"><span className="mb-1 block text-[12px] text-muted">Time zone</span>
        <select className={`${inputCls} !h-9`} value={tz} onChange={(e) => onTz(e.target.value)}>
          {[...new Set([local, tz, "UTC", ...list])].map((z) => <option key={z} value={z}>{z === local ? `${z} (this device)` : z}</option>)}
        </select>
      </label>
      <p className="hidden text-[11px] leading-relaxed text-muted lg:block">Keys: M month, W week, D day, A agenda, T today, ← → move, N new, / search.</p>
    </aside>
  );
}
