"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import { Button } from "@/components/Button";
import { FolderPicker } from "@/components/FolderPicker";
import { areaCls, inputCls } from "@/components/ui";
import { api } from "@/lib/bridge";
import { useToast } from "@/lib/toast";
import type { MailAccount, MailDraft } from "@/lib/types";
import type { Contact } from "@/lib/workspace";
import { mail } from "./api";
import { AddressField } from "./AddressField";
import { baseName, sizeText } from "./format";

export const AUTOSAVE_MS = 4_000, AUTOSAVE_WITH_FILES_MS = 20_000;
export const emptyDraft = (): MailDraft => ({ to: "", cc: "", bcc: "", subject: "", body: "", threadId: "", inReplyTo: "", references: "", attachments: [], keep: [] });
const hasContent = (d: MailDraft) => !!(d.to.trim() || d.cc.trim() || d.subject.trim() || d.body.trim() || d.attachments.length || d.keep.length);

type Props = { acct: MailAccount; initial: MailDraft & { messageId?: string }; narrow: boolean; onSend: (draft: MailDraft) => void; onClose: () => void; onDiscarded: () => void };

/** The writing window: To / Cc / Bcc with contact suggestions, subject, body, attachments, and a draft that saves itself while you type. */
export function Compose({ acct, initial, narrow, onSend, onClose, onDiscarded }: Props) {
  const toast = useToast();
  const rich = acct.id === "google";
  const [d, setD] = useState<MailDraft>(initial);
  const [more, setMore] = useState(!!(initial.cc || initial.bcc));
  const [contacts, setContacts] = useState<Contact[]>([]);
  const [picking, setPicking] = useState(false);
  const [status, setStatus] = useState("");
  const draftId = useRef(initial.draftId ?? ""), msgId = useRef(initial.messageId ?? ""), dirty = useRef(false), saving = useRef(false), latest = useRef(d);
  const body = useRef<HTMLTextAreaElement>(null);
  latest.current = d;

  useEffect(() => { body.current?.setSelectionRange(0, 0); if (initial.to) body.current?.focus(); }, [initial.to]);
  useEffect(() => { if (rich) void api<Contact[]>("contacts.list", { provider: acct.id, query: "" }).then(setContacts).catch(() => setContacts([])); }, [acct.id, rich]);
  const edit = (patch: Partial<MailDraft>) => { dirty.current = true; setD((x) => ({ ...x, ...patch })); };

  const save = useCallback(async (): Promise<boolean> => {
    if (!rich || saving.current || !dirty.current || !hasContent(latest.current)) return true;
    saving.current = true; dirty.current = false; setStatus("Saving…");
    try {
      const sent = latest.current;
      const r = await mail.saveDraft(acct.id, { ...sent, draftId: draftId.current || undefined });
      const old = msgId.current;
      draftId.current = r.draftId; msgId.current = r.id;
      if (old) setD((x) => ({ ...x, keep: x.keep.map((k) => (k.messageId === old ? { ...k, messageId: r.id } : k)) }));   // the draft's own message id changes on every save
      setStatus("Draft saved");
      return true;
    } catch (e) { dirty.current = true; setStatus("Couldn't save the draft"); toast(e); return false; } finally { saving.current = false; }
  }, [acct.id, rich, toast]);

  useEffect(() => {
    if (!rich || !dirty.current) return;
    const t = setTimeout(() => void save(), d.attachments.length || d.keep.length ? AUTOSAVE_WITH_FILES_MS : AUTOSAVE_MS);
    return () => clearTimeout(t);
  }, [d, rich, save]);

  const discard = async () => {
    if (draftId.current) await mail.deleteDraft(acct.id, draftId.current).catch(toast);
    onDiscarded();
  };
  const saveAndClose = async () => { if (await save()) onClose(); };
  const send = () => onSend({ ...d, draftId: draftId.current || undefined });
  const addFiles = (paths: string[]) => edit({ attachments: [...d.attachments, ...paths.filter((p) => !d.attachments.some((a) => a.path === p)).map((path) => ({ path }))] });

  return (
    <section role="dialog" aria-label="New message" className={`glass absolute z-30 flex flex-col gap-2 rounded-card p-4 !bg-[#171a21] ${narrow ? "inset-2" : "bottom-3 right-3 top-3 w-[min(640px,62%)]"}`}>
      <div className="flex items-center justify-between">
        <h2 className="text-[15px] font-semibold">{d.subject || "New message"}</h2>
        <button onClick={() => void saveAndClose()} aria-label="Save draft and close" className="text-muted hover:text-ink">✕</button>
      </div>
      <AddressField label="To" value={d.to} onChange={(to) => edit({ to })} contacts={contacts} autoFocus={!initial.to} />
      {more ? (<><AddressField label="Cc" value={d.cc} onChange={(cc) => edit({ cc })} contacts={contacts} /><AddressField label="Bcc" value={d.bcc} onChange={(bcc) => edit({ bcc })} contacts={contacts} /></>)
        : <button className="self-start pl-12 text-[12px] text-muted hover:text-ink" onClick={() => setMore(true)}>Cc / Bcc</button>}
      <div className="flex items-center gap-2"><label htmlFor="mail-subject" className="w-10 shrink-0 text-[12px] text-muted">Subject</label>
        <input id="mail-subject" className={inputCls} value={d.subject} maxLength={300} onChange={(e) => edit({ subject: e.target.value })} /></div>
      <textarea ref={body} className={`${areaCls} min-h-[160px] flex-1`} value={d.body} onChange={(e) => edit({ body: e.target.value })} aria-label="Message" />
      {(d.attachments.length > 0 || d.keep.length > 0) && (
        <ul className="flex flex-wrap gap-2" aria-label="Attachments">
          {d.keep.map((k, i) => (<li key={`k${i}`} className="glass flex items-center gap-2 rounded-btn px-2 py-1 text-[12px]">{k.filename}<span className="text-muted">{sizeText(k.size)}</span>
            <button aria-label={`Remove ${k.filename}`} onClick={() => edit({ keep: d.keep.filter((_, j) => j !== i) })}>✕</button></li>))}
          {d.attachments.map((a) => (<li key={a.path} className="glass flex items-center gap-2 rounded-btn px-2 py-1 text-[12px]">{baseName(a.path)}
            <button aria-label={`Remove ${baseName(a.path)}`} onClick={() => edit({ attachments: d.attachments.filter((x) => x.path !== a.path) })}>✕</button></li>))}
        </ul>
      )}
      <div className="flex items-center gap-2">
        <Button kind="primary" onClick={send}>Send</Button>
        {rich && <Button onClick={() => setPicking(true)} aria-label="Attach files">Attach</Button>}
        <span className="flex-1 text-[12px] text-muted" role="status">{status}</span>
        <Button kind="danger" onClick={() => void discard()}>Discard</Button>
      </div>
      {rich && <FolderPicker open={picking} files title="Attach files" pickLabel="Attach" onPick={() => setPicking(false)} onPickFiles={(paths) => { setPicking(false); addFiles(paths); }} onClose={() => setPicking(false)} z="z-50" />}
    </section>
  );
}
