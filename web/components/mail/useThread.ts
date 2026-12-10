"use client";
import { useCallback, useEffect, useState } from "react";
import { useToast } from "@/lib/toast";
import type { MailMessage, MailProvider, MailThread } from "@/lib/types";
import { mail } from "./api";

type Loose = Partial<MailMessage> & { id: string; body?: string };
const asMessage = (m: Loose): MailMessage => ({
  threadId: m.id, from: "", to: "", cc: "", bcc: "", replyTo: "", subject: "", snippet: "", date: "", dateHeader: "", unread: false, starred: false, important: false,
  labels: [], messageId: "", inReplyTo: "", references: "", text: m.body ?? "", html: "", blockedImages: 0, attachments: [], unsubscribe: { url: "", mailto: "" }, ...m,
});

/** The open conversation. Held only while it is open: nothing is cached once it closes. */
export function useThread(provider: MailProvider, id: string | null) {
  const toast = useToast();
  const [thread, setThread] = useState<MailThread | null>(null);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    setThread(null);
    if (!id) return;
    let live = true;
    setLoading(true);
    const load = provider === "google" ? mail.thread(provider, id)
      : mail.message(provider, id).then((m): MailThread => ({ id, subject: m.subject, messages: [asMessage(m as Loose)] }));
    load.then((t) => { if (live) setThread(t); }).catch((e) => { if (live) toast(e); }).finally(() => { if (live) setLoading(false); });
    return () => { live = false; };
  }, [provider, id, toast]);

  const replace = useCallback((m: MailMessage) => setThread((t) => (t ? { ...t, messages: t.messages.map((x) => (x.id === m.id ? m : x)) } : t)), []);
  const markAllRead = useCallback(() => setThread((t) => (t ? { ...t, messages: t.messages.map((x) => ({ ...x, unread: false })) } : t)), []);
  return { thread, loading, replace, markAllRead };
}
