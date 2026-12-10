"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import { useNotify, useToast } from "@/lib/toast";
import type { MailDraft, MailProvider } from "@/lib/types";
import { mail } from "./api";
import { UNDO_MS } from "./useMailbox";

const deliver = (provider: MailProvider, d: MailDraft) => (provider === "google" ? mail.send(provider, d) : mail.sendBasic(provider, d.to, d.subject, d.body));

/** Undo send: a message is held for a few seconds inside this page, then sent. If the page closes meanwhile it is sent at once (never lost, never dropped).
 *  If sending fails the draft comes back so nothing typed is lost. No timers run once the page is gone. */
export function useOutbox(provider: MailProvider, onSent: () => void, onRestore: (d: MailDraft) => void) {
  const toast = useToast(), notify = useNotify();
  const [held, setHeld] = useState<MailDraft | null>(null);
  const item = useRef<{ draft: MailDraft; timer: ReturnType<typeof setTimeout> } | null>(null);

  const fire = useCallback(async (draft: MailDraft) => {
    item.current = null; setHeld(null);
    try { await deliver(provider, draft); notify("Sent"); onSent(); } catch (e) { toast(e); onRestore(draft); }
  }, [provider, notify, toast, onSent, onRestore]);

  const hold = useCallback((draft: MailDraft) => {
    if (item.current) clearTimeout(item.current.timer);
    item.current = { draft, timer: setTimeout(() => void fire(draft), UNDO_MS) };
    setHeld(draft);
  }, [fire]);

  const undo = useCallback(() => {
    const cur = item.current;
    if (!cur) return;
    clearTimeout(cur.timer); item.current = null; setHeld(null); onRestore(cur.draft);
  }, [onRestore]);

  useEffect(() => () => {
    const cur = item.current;
    if (cur) { clearTimeout(cur.timer); void deliver(provider, cur.draft).catch(() => undefined); }       // leaving Mail sends what was held
  }, [provider]);

  return { held, hold, undo };
}
