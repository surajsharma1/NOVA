"use client";
import { useEffect, useState } from "react";
import { Button } from "@/components/Button";
import { Empty, Tag } from "@/components/ui";
import type { MailAction, MailLabel, MailMessage, MailProvider, MailRow, MailThread } from "@/lib/types";
import { SYSTEM } from "./format";
import { ThreadMessage } from "./ThreadMessage";
import { Toolbar } from "./Toolbar";

type Props = {
  provider: MailProvider; row: MailRow | null; thread: MailThread | null; loading: boolean; folder: string; labels: MailLabel[]; narrow: boolean;
  onBack: () => void; onAct: (a: MailAction, rows: MailRow[]) => void; onRelabel: (rows: MailRow[], add: string[], remove: string[]) => void;
  onDeleteForever: (rows: MailRow[]) => void; onChange: (m: MailMessage) => void;
  onReply: (m: MailMessage, mode: "reply" | "reply_all" | "forward") => void; onMailto: (address: string) => void;
};

/** The reading pane: the open conversation, oldest message first, with the latest (and every unread) message expanded. */
export function Reading(p: Props) {
  const { row, thread, provider } = p;
  const rich = provider === "google";
  const [open, setOpen] = useState<Set<string>>(new Set());
  useEffect(() => {
    if (!thread) return;
    const last = thread.messages[thread.messages.length - 1];
    setOpen(new Set(thread.messages.filter((m) => m.unread || m.id === last?.id).map((m) => m.id)));
  }, [thread?.id]);                                                       // eslint-disable-line react-hooks/exhaustive-deps

  if (!row) return <Empty>Select a conversation to read it</Empty>;
  const toggle = (id: string) => setOpen((s) => { const n = new Set(s); if (n.has(id)) n.delete(id); else n.add(id); return n; });
  const userLabels = row.labels.map((id) => p.labels.find((l) => l.kind === "label" && l.id === id)).filter((l): l is MailLabel => !!l && !SYSTEM.has(l.id));
  const everyOpen = !!thread && thread.messages.every((m) => open.has(m.id));

  return (
    <div className="flex h-full min-h-0 flex-col gap-3">
      <div className="flex shrink-0 flex-wrap items-center gap-2">
        <Button className="!h-8 !px-3 !text-[12px]" onClick={p.onBack} aria-label="Close this message and go back to the list" title="Close (Esc)">✕ Close</Button>
        <Toolbar targets={[row]} folder={p.folder} labels={p.labels} rich={rich} onAct={p.onAct} onRelabel={p.onRelabel} onDeleteForever={p.onDeleteForever} />
      </div>
      <div className="scroll-fade min-h-0 flex-1 overflow-y-auto pr-1">
        <div className="flex flex-wrap items-center gap-2">
          <h2 className="text-[18px] font-semibold">{thread?.subject || row.subject}</h2>
          {userLabels.map((l) => <Tag key={l.id} tone="accent">{l.name}</Tag>)}
          {thread && thread.messages.length > 1 && (
            <Button className="ml-auto !h-7 !px-3 !text-[12px]" onClick={() => setOpen(everyOpen ? new Set() : new Set(thread.messages.map((m) => m.id)))}>{everyOpen ? "Collapse all" : "Expand all"}</Button>
          )}
        </div>
        {p.loading && !thread && <Empty className="!min-h-[30vh]">Loading…</Empty>}
        <ul className="mt-3 grid gap-3" aria-label="Messages in this conversation">
          {thread?.messages.map((m) => (
            <ThreadMessage key={m.id} provider={provider} m={m} open={open.has(m.id)} onToggle={() => toggle(m.id)} onChange={p.onChange} onReply={p.onReply} onMailto={p.onMailto} rich={rich} />
          ))}
        </ul>
      </div>
    </div>
  );
}
