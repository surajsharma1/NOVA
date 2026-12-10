"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import { Button } from "@/components/Button";
import { Confirm } from "@/components/Confirm";
import { inputCls } from "@/components/ui";
import { useNotify, useToast } from "@/lib/toast";
import type { MailAccount, MailAction, MailDraft, MailMessage, MailRow } from "@/lib/types";
import { mail } from "./api";
import { Compose, emptyDraft } from "./Compose";
import { addrOf } from "./format";
import { MessageList } from "./MessageList";
import { Reading } from "./Reading";
import { SignatureDialog } from "./SignatureDialog";
import { Sidebar } from "./Sidebar";
import { UndoBar } from "./UndoBar";
import { useMailbox } from "./useMailbox";
import { useOutbox } from "./useOutbox";
import { useShortcuts } from "./useShortcuts";
import { useThread } from "./useThread";

const NARROW = 900, ROOMY = 1100;
const withSignature = (d: MailDraft, sig: string): MailDraft => (sig && !d.draftId ? { ...d, body: `\n\n-- \n${sig}${d.body}` } : d);

function useWidth() {
  const ref = useRef<HTMLDivElement>(null);
  const [w, setW] = useState(1280);
  useEffect(() => {
    const el = ref.current;
    if (!el || typeof ResizeObserver === "undefined") return;
    const ro = new ResizeObserver(([e]) => setW(Math.round(e.contentRect.width)));
    ro.observe(el);
    return () => ro.disconnect();
  }, []);
  return { ref, w };
}

function SearchBar({ value, onSubmit, inputRef }: { value: string; onSubmit: (q: string) => void; inputRef: React.RefObject<HTMLInputElement | null> }) {
  const [q, setQ] = useState(value);
  useEffect(() => { setQ(value); }, [value]);
  return (
    <form className="flex gap-2" role="search" onSubmit={(e) => { e.preventDefault(); onSubmit(q.trim()); }}>
      <input ref={inputRef} className={inputCls} value={q} onChange={(e) => setQ(e.target.value)} aria-label="Search mail" placeholder="Search mail  (from: to: subject: has:attachment is:unread label: after: before:)" />
      {value && <Button className="!px-4" onClick={() => { setQ(""); onSubmit(""); }}>Clear</Button>}
    </form>
  );
}

/** Mail for a connected account: label sidebar | conversation list | reading pane, plus the composer. Nothing runs here once the page is closed. */
export function MailApp({ acct, onReconnect }: { acct: MailAccount; onReconnect: () => void }) {
  const toast = useToast(), notify = useNotify();
  const rich = acct.id === "google";
  const box = useMailbox(acct);
  const { ref: wrap, w } = useWidth();
  const narrow = w < NARROW;
  const searchRef = useRef<HTMLInputElement>(null);
  const [openId, setOpenId] = useState<string | null>(null);
  const [composer, setComposer] = useState<(MailDraft & { messageId?: string }) | null>(null);
  const [signatureOpen, setSignatureOpen] = useState(false), [forever, setForever] = useState<MailRow[] | null>(null);
  const [stash, setStash] = useState<MailRow | null>(null);

  const row = box.rows?.find((r) => r.id === openId) ?? (stash?.id === openId ? stash : null);
  const { thread, loading, replace, markAllRead } = useThread(acct.id, row && !row.isDraft ? row.id : null);
  const outbox = useOutbox(acct.id, () => { void box.quietReload(); void box.loadCounts(["INBOX", "DRAFT"]); }, (d) => setComposer(d));

  useEffect(() => { setOpenId(null); }, [acct.id, box.folder, box.query]);
  const targets = useCallback((): MailRow[] => (box.selected.size ? (box.rows ?? []).filter((r) => box.selected.has(r.id)) : row ? [row] : []), [box.selected, box.rows, row]);

  const open = async (r: MailRow) => {
    if (r.isDraft && r.draftId) {
      try { setComposer(await mail.getDraft(acct.id, r.draftId)); } catch (e) { toast(e); }
      return;
    }
    setStash(r); setOpenId(r.id);
    if (r.unread) { void box.act("read", [r], { silent: true }); markAllRead(); }
  };

  const act = (a: MailAction, rows: MailRow[]) => { void box.act(a, rows); if (a === "unread") setOpenId(null); };
  const compose = async (initial?: MailDraft) => {
    const sig = rich ? await mail.signature().then((r) => r.signature).catch(() => "") : "";
    setComposer(withSignature(initial ?? emptyDraft(), sig));
  };
  const reply = async (m: MailMessage, mode: "reply" | "reply_all" | "forward") => {
    if (!rich) { await compose({ ...emptyDraft(), to: addrOf(m.from), subject: `Re: ${m.subject}` }); return; }
    try { await compose(await mail.context(acct.id, m.id, mode)); } catch (e) { toast(e); }
  };
  const mailto = (address: string) => void compose({ ...emptyDraft(), to: address });
  const lastMessage = () => thread?.messages[thread.messages.length - 1];
  const step = (d: 1 | -1) => {
    const list = box.rows ?? [];
    const i = list.findIndex((r) => r.id === openId);
    const nextRow = list[Math.min(list.length - 1, Math.max(0, i < 0 ? 0 : i + d))];
    if (nextRow) void open(nextRow);
  };

  useShortcuts({
    c: () => void compose(), "/": () => searchRef.current?.focus(), j: () => step(1), k: () => step(-1), u: () => setOpenId(null), Escape: () => setOpenId(null),
    r: () => { const m = lastMessage(); if (m) void reply(m, "reply"); }, a: () => { const m = lastMessage(); if (m && rich) void reply(m, "reply_all"); },
    f: () => { const m = lastMessage(); if (m && rich) void reply(m, "forward"); },
    e: () => { if (rich) act("archive", targets()); }, "#": () => act("trash", targets()),
    s: () => { const t = targets(); if (rich && t.length) act(t.every((x) => x.starred) ? "unstar" : "star", t); },
  }, !composer && !signatureOpen && !forever);

  const labelOp = (fn: () => Promise<unknown>, done?: string) => fn().then(() => box.loadLabels()).then(() => box.loadCounts()).then(() => { if (done) notify(done); }).catch(toast);

  return (
    <div ref={wrap} className="relative flex h-full min-h-0 flex-col gap-2">
      {acct.needsReconnect && (
        <div role="status" className="flex shrink-0 items-center gap-3 rounded-btn bg-accent/15 px-3 py-2 text-[12px]">
          <span>NOVA now needs a few more permissions for the full mail client. Sign in again to enable labels, drafts and sending with attachments.</span>
          <Button className="!h-7 !px-3 !text-[12px]" onClick={onReconnect}>Reconnect</Button>
        </div>
      )}
      <div className={`min-h-0 flex-1 ${narrow || row ? "flex flex-col gap-2" : "grid gap-3"}`} style={narrow || row ? undefined : { gridTemplateColumns: `${w < ROOMY ? 168 : 210}px minmax(0, 1fr)` }}>
        {!row && <Sidebar labels={box.labels} counts={box.counts} folder={box.folder} rich={rich} narrow={narrow} onFolder={box.setFolder} onCompose={() => void compose()}
          onSignature={() => setSignatureOpen(true)}
          onCreate={(name) => labelOp(() => mail.createLabel(acct.id, name), "Label created")}
          onRename={(id, name) => labelOp(() => mail.renameLabel(acct.id, id, name), "Label renamed")}
          onDelete={(id) => labelOp(async () => { await mail.deleteLabel(acct.id, id); if (box.folder === id) box.setFolder("INBOX"); }, "Label deleted")} />}
        {!row && (
          <div className="flex min-h-0 min-w-0 flex-1 flex-col gap-2">
            <SearchBar value={box.query} onSubmit={box.setQuery} inputRef={searchRef} />
            <MessageList rows={box.rows} failed={box.failed} next={box.next} openId={openId} selected={box.selected} folder={box.folder} labels={box.labels} rich={rich}
              onOpen={(r) => void open(r)} onToggle={box.toggle} onSelectAll={(on) => box.setSelected(on ? new Set((box.rows ?? []).map((r) => r.id)) : new Set())}
              onMore={() => void box.loadMore()} onRetry={() => void box.reload()} onAct={act} onRelabel={(rows, a, r) => void box.relabel(rows, a, r)} onDeleteForever={setForever} />
          </div>
        )}
        {row && (
          <article className="glass min-h-0 flex-1 overflow-hidden rounded-card p-4" aria-label="Reading pane">
            <Reading provider={acct.id} row={row} thread={thread} loading={loading} folder={box.folder} labels={box.labels} narrow={narrow} onBack={() => setOpenId(null)} onAct={act}
              onRelabel={(rows, a, r) => void box.relabel(rows, a, r)} onDeleteForever={setForever} onChange={replace} onReply={(m, mode) => void reply(m, mode)} onMailto={mailto} />
          </article>
        )}
      </div>
      {composer && <Compose key={composer.draftId ?? "new"} acct={acct} initial={composer} narrow={narrow} onSend={(d) => { setComposer(null); outbox.hold(d); }}
        onClose={() => { setComposer(null); void box.loadCounts(["DRAFT"]); if (box.folder === "DRAFT") void box.quietReload(); }} onDiscarded={() => { setComposer(null); notify("Draft discarded"); }} />}
      {outbox.held ? <UndoBar text="Sending…" onUndo={outbox.undo} onDismiss={outbox.undo} label="Undo send" />
        : box.undo && <UndoBar text={box.undo.text} onUndo={() => { const u = box.undo; box.clearUndo(); void u?.run().catch(toast); }} onDismiss={box.clearUndo} />}
      <SignatureDialog open={signatureOpen} onClose={() => setSignatureOpen(false)} />
      <Confirm open={!!forever} title="Delete forever?" message="This permanently deletes the selected messages. It can't be undone." confirmText="Delete forever"
        onConfirm={() => { const rows = forever; setForever(null); if (rows) void box.act("delete", rows); }} onCancel={() => setForever(null)} />
    </div>
  );
}
