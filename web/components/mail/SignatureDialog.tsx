"use client";
import { useEffect, useState } from "react";
import { Button } from "@/components/Button";
import { areaCls } from "@/components/ui";
import { useNotify, useToast } from "@/lib/toast";
import { mail } from "./api";

/** Edit the signature that new messages start with (stored in NOVA's settings on this computer). */
export function SignatureDialog({ open, onClose }: { open: boolean; onClose: () => void }) {
  const toast = useToast(), notify = useNotify();
  const [text, setText] = useState("");
  useEffect(() => { if (open) void mail.signature().then((r) => setText(r.signature)).catch(toast); }, [open, toast]);
  if (!open) return null;
  const save = () => mail.setSignature(text).then(() => { notify("Signature saved"); onClose(); }).catch(toast);
  return (
    <div className="fixed inset-0 z-40 grid place-items-center bg-black/60" onClick={onClose} onKeyDown={(e) => e.key === "Escape" && onClose()}>
      <div role="dialog" aria-modal="true" aria-label="Signature" className="glass w-[420px] max-w-[92vw] rounded-card p-6" onClick={(e) => e.stopPropagation()}>
        <h2 className="text-[18px] font-bold">Signature</h2>
        <p className="mt-1 text-muted">Added to the end of new messages. You can still edit it while writing.</p>
        <textarea className={`${areaCls} mt-3`} rows={5} maxLength={2000} value={text} onChange={(e) => setText(e.target.value)} aria-label="Signature text" autoFocus />
        <div className="mt-4 flex justify-end gap-2"><Button onClick={onClose}>Cancel</Button><Button kind="primary" onClick={() => void save()}>Save</Button></div>
      </div>
    </div>
  );
}
