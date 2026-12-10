"use client";
import { Button } from "@/components/Button";
import { Confirm } from "@/components/Confirm";
import type { CalEventFull } from "@/lib/workspace";

/** Delete confirmation; a repeating event asks whether to remove just this one or the whole series. */
export function DeleteDialog({ event, onCancel, onDelete }: { event: CalEventFull | null; onCancel: () => void; onDelete: (scope: "this" | "all") => void }) {
  if (event?.recurring) {
    return (
      <div className="fixed inset-0 z-50 grid place-items-center bg-black/60 p-3" onClick={onCancel} onKeyDown={(k) => k.key === "Escape" && onCancel()}>
        <section role="dialog" aria-label="Delete repeating event" className="glass w-[min(380px,100%)] rounded-card p-6" onClick={(e) => e.stopPropagation()}>
          <h2 className="text-[18px] font-bold">Delete repeating event?</h2>
          <p className="mt-2 break-words text-muted">{event.title}</p>
          <div className="mt-5 grid gap-2">
            <Button kind="danger" autoFocus onClick={() => onDelete("this")}>This event</Button>
            <Button kind="danger" onClick={() => onDelete("all")}>All events</Button>
            <Button onClick={onCancel}>Cancel</Button>
          </div>
        </section>
      </div>
    );
  }
  return <Confirm open={!!event} title="Delete event?" message={event?.title ?? ""} onConfirm={() => onDelete("this")} onCancel={onCancel} />;
}
