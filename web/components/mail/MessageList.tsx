"use client";
import { Button } from "@/components/Button";
import { Empty } from "@/components/ui";
import type { MailAction, MailLabel, MailRow } from "@/lib/types";
import { SYSTEM, nameOf, when } from "./format";
import { Toolbar } from "./Toolbar";

type Props = {
  rows: MailRow[] | null; failed: boolean; next: string; openId: string | null; selected: Set<string>; folder: string; labels: MailLabel[]; rich: boolean;
  onOpen: (r: MailRow) => void; onToggle: (id: string) => void; onSelectAll: (on: boolean) => void; onMore: () => void; onRetry: () => void;
  onAct: (a: MailAction, rows: MailRow[]) => void; onRelabel: (rows: MailRow[], add: string[], remove: string[]) => void; onDeleteForever: (rows: MailRow[]) => void;
};

function Row({ r, active, checked, labels, rich, onOpen, onToggle, onStar }: { rich: boolean; r: MailRow; active: boolean; checked: boolean; labels: MailLabel[]; onOpen: () => void; onToggle: () => void; onStar: () => void }) {
  const chips = r.labels.map((id) => labels.find((l) => l.id === id && l.kind === "label")).filter((l) => l && !SYSTEM.has(l.id));
  return (
    <li className={`group flex items-start gap-2 border-b border-white/5 px-2 py-2 ${active ? "bg-white/[0.1]" : "hover:bg-white/[0.05]"}`}>
      <input type="checkbox" checked={checked} onChange={onToggle} aria-label={`Select conversation: ${r.subject}`} className="mt-1 accent-[var(--color-accent)]" />
      {rich && <button onClick={onStar} aria-label={r.starred ? "Remove star" : "Add star"} aria-pressed={r.starred} className={`mt-[-2px] text-[16px] ${r.starred ? "text-yellow-300" : "text-muted/60 hover:text-ink"}`}>{r.starred ? "★" : "☆"}</button>}
      <button onClick={onOpen} className="min-w-0 flex-1 text-left">
        <span className="flex justify-between gap-2">
          <span className={`truncate ${r.unread ? "font-semibold" : "text-muted"}`}>{r.isDraft && <span className="mr-1 text-danger">Draft</span>}{nameOf(r.from)}{r.count > 1 && <span className="ml-1 text-[11px] text-muted">{r.count}</span>}</span>
          <span className="shrink-0 text-[11px] text-muted">{when(r.date)}</span>
        </span>
        <span className={`block truncate ${r.unread ? "font-semibold" : ""}`}>{r.subject}</span>
        <span className="block truncate text-[12px] text-muted">{chips.map((l) => <span key={l!.id} className="mr-1.5 rounded bg-accent/20 px-1.5 text-[10px] text-ink">{l!.name}</span>)}{r.snippet}</span>
      </button>
    </li>
  );
}

/** The middle pane: conversations, bold when unread, with checkboxes and a bulk action bar. */
export function MessageList(p: Props) {
  const picked = (p.rows ?? []).filter((r) => p.selected.has(r.id));
  const all = !!p.rows?.length && picked.length === p.rows.length;
  return (
    <div className="flex min-h-0 flex-col">
      <div className="flex min-h-9 shrink-0 flex-wrap items-center gap-2 border-b border-white/10 px-2 pb-2">
        <input type="checkbox" checked={all} onChange={(e) => p.onSelectAll(e.target.checked)} aria-label="Select all conversations" disabled={!p.rows?.length} className="accent-[var(--color-accent)]" />
        {picked.length > 0 ? (
          <>
            <span className="text-[12px] text-muted">{picked.length} selected</span>
            <Toolbar targets={picked} folder={p.folder} labels={p.labels} rich={p.rich} onAct={p.onAct} onRelabel={p.onRelabel} onDeleteForever={p.onDeleteForever} />
          </>
        ) : <Button className="!h-7 !px-3 !text-[12px]" onClick={p.onRetry} aria-label="Refresh the list">Refresh</Button>}
      </div>
      <ul className="scroll-fade min-h-0 flex-1 overflow-y-auto" aria-label="Conversations" aria-busy={p.rows === null}>
        {p.rows === null && <li><Empty>Loading…</Empty></li>}
        {p.failed && <li><Empty tone="error" title="Couldn't load your mail" action={<Button onClick={p.onRetry}>Try again</Button>}>Check your connection and try again.</Empty></li>}
        {p.rows?.length === 0 && !p.failed && <li><Empty>Nothing here</Empty></li>}
        {p.rows?.map((r) => (
          <Row key={r.id} rich={p.rich} r={r} active={p.openId === r.id} checked={p.selected.has(r.id)} labels={p.labels} onOpen={() => p.onOpen(r)} onToggle={() => p.onToggle(r.id)}
            onStar={() => p.onAct(r.starred ? "unstar" : "star", [r])} />
        ))}
        {p.next && <li className="p-2 text-center"><Button onClick={p.onMore}>Load more</Button></li>}
      </ul>
    </div>
  );
}
