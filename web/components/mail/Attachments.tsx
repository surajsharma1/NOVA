"use client";
import { useState } from "react";
import { Button } from "@/components/Button";
import { FolderPicker } from "@/components/FolderPicker";
import { useNotify, useToast } from "@/lib/toast";
import type { MailAttachment, MailProvider } from "@/lib/types";
import { mail } from "./api";
import { sizeText } from "./format";

/** The files attached to a message: save (to ~/Downloads, or a folder you pick) and open after saving. */
export function Attachments({ provider, messageId, items }: { provider: MailProvider; messageId: string; items: MailAttachment[] }) {
  const toast = useToast(), notify = useNotify();
  const [saved, setSaved] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState<string | null>(null);
  const [pick, setPick] = useState<MailAttachment | null>(null);
  if (!items.length) return null;
  const key = (a: MailAttachment) => `${a.id}:${a.partId}`;

  const save = async (a: MailAttachment, folder = "") => {
    setBusy(key(a));
    try {
      const r = await mail.saveAttachment(provider, messageId, a.id, a.filename, a.partId, folder);
      setSaved((s) => ({ ...s, [key(a)]: r.path }));
      notify(`Saved as ${r.name}`);
    } catch (e) { toast(e); } finally { setBusy(null); }
  };

  return (
    <ul className="mt-3 flex flex-wrap gap-2" aria-label="Attachments">
      {items.map((a) => (
        <li key={key(a)} className="glass flex items-center gap-2 rounded-btn px-3 py-1.5 text-[12px]">
          <span className="max-w-[200px] truncate" title={a.filename}>{a.filename}</span>
          <span className="text-muted">{sizeText(a.size)}</span>
          <Button className="!h-7 !px-3 !text-[12px]" disabled={busy === key(a)} onClick={() => void save(a)} aria-label={`Save ${a.filename} to Downloads`}>{busy === key(a) ? "Saving…" : "Save"}</Button>
          <Button className="!h-7 !px-3 !text-[12px]" onClick={() => setPick(a)} aria-label={`Save ${a.filename} to a folder`}>Save to…</Button>
          {saved[key(a)] && <Button className="!h-7 !px-3 !text-[12px]" onClick={() => void mail.openSaved(saved[key(a)]).catch(toast)}>Open</Button>}
        </li>
      ))}
      <FolderPicker open={!!pick} title="Save attachment to…" pickLabel="Save here" onClose={() => setPick(null)} onPick={(folder) => { const a = pick; setPick(null); if (a) void save(a, folder); }} />
    </ul>
  );
}
