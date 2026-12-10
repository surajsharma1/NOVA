"use client";
import { Button } from "@/components/Button";
import type { ContactFull } from "@/lib/workspace";
import { Avatar } from "./Avatar";
import { label } from "./util";

/** Suggested merges: each group shares an email, a phone number or a name. Merging keeps the first contact and folds the rest into it. */
export function Duplicates({ groups, busy, onMerge, onClose }: { groups: ContactFull[][]; busy: boolean; onMerge: (g: ContactFull[]) => void; onClose: () => void }) {
  return (
    <div className="glass grid gap-2 rounded-card p-4">
      <div className="flex items-center justify-between">
        <h3 className="font-bold">Merge &amp; fix · {groups.length} suggestion{groups.length === 1 ? "" : "s"}</h3>
        <button type="button" className="cursor-pointer text-[13px] text-muted hover:text-ink" onClick={onClose}>Close</button>
      </div>
      {groups.length === 0 && <p className="text-muted">No duplicates found.</p>}
      {groups.map((g) => (
        <div key={g.map((c) => c.id).join()} className="flex flex-wrap items-center gap-3 rounded-btn bg-white/[0.05] p-2">
          <div className="flex min-w-0 flex-1 flex-wrap gap-3">
            {g.map((c) => (
              <span key={c.id} className="flex min-w-0 items-center gap-2"><Avatar c={c} size={28} /><span className="min-w-0"><span className="block truncate">{label(c)}</span><span className="block truncate text-[12px] text-muted">{c.email || c.phone}</span></span></span>
            ))}
          </div>
          <Button kind="primary" disabled={busy} onClick={() => onMerge(g)}>Merge</Button>
        </div>
      ))}
    </div>
  );
}
