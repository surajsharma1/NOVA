"use client";
import { useState } from "react";
import { Button } from "@/components/Button";
import { areaCls, inputCls } from "@/components/ui";
import { api } from "@/lib/bridge";
import { useToast } from "@/lib/toast";
import type { NovaDraft } from "@/lib/types";

type Edited = { ok: boolean; say: string; draft: NovaDraft | null };
const LABELS: Record<string, string> = { to: "To", subject: "Subject", body: "Message" };

/** An e-mail Nova wrote and is holding for you: change anything, then send it, keep it as a Gmail draft, or throw it away. Nothing leaves until you press Send. */
export function DraftCard({ draft, busy, onSend, onDiscard, onSaved }: { draft: NovaDraft; busy: boolean; onSend: () => void; onDiscard: () => void; onSaved: (say: string) => void }) {
  const toast = useToast();
  const [fields, setFields] = useState(draft.fields);
  const [working, setWorking] = useState(false);
  const reply = draft.tool === "reply_email";

  const apply = async (): Promise<boolean> => {
    const r = await api<Edited>("assistant.editDraft", { fields });
    if (!r.ok) { toast(new Error(r.say)); return false; }
    return true;
  };
  const send = async () => { setWorking(true); try { if (await apply()) onSend(); } catch (e) { toast(e); } finally { setWorking(false); } };
  const save = async () => {
    setWorking(true);
    try { const r = await api<Edited>("assistant.saveDraft", { fields }); if (r.ok) onSaved(r.say); else toast(new Error(r.say)); }
    catch (e) { toast(e); } finally { setWorking(false); }
  };

  return (
    <div className="mb-3 grid max-w-[88%] gap-2 rounded-card border border-accent/40 bg-accent/5 p-3" role="form" aria-label={reply ? "Reply draft" : "Email draft"}>
      <div className="text-[12px] text-muted">{reply ? "Reply to send" : "Email to send"}. Edit it if you like, nothing is sent until you press Send.</div>
      {reply && <div className="text-[12.5px]">{draft.question.replace(/\?$/, "").replace(/, saying:.*$/s, "")}</div>}
      {Object.entries(fields).map(([k, v]) => (
        <label key={k} className="grid gap-1 text-[12px] text-muted">{LABELS[k] ?? k}
          {k === "body" ? <textarea className={`${areaCls} !h-auto !min-h-[110px] !text-[13.5px] !text-ink`} rows={Math.min(18, Math.max(5, v.split("\n").length + Math.ceil(v.length / 85)))} value={v} onChange={(e) => setFields({ ...fields, [k]: e.target.value })} />
            : <input className={`${inputCls} !text-ink`} value={v} onChange={(e) => setFields({ ...fields, [k]: e.target.value })} />}
        </label>
      ))}
      <div className="flex flex-wrap items-center gap-2">
        <Button kind="primary" disabled={busy || working} onClick={() => void send()}>Send</Button>
        {!reply && <Button disabled={busy || working} onClick={() => void save()}>Save as draft</Button>}
        <Button disabled={busy || working} onClick={onDiscard}>Discard</Button>
      </div>
    </div>
  );
}
