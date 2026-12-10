"use client";
import { useCallback, useEffect, useState } from "react";
import { Button } from "@/components/Button";
import { MailApp } from "@/components/mail/MailApp";
import { Setup } from "@/components/mail/Setup";
import { Empty, Page, Tag, chip } from "@/components/ui";
import { api } from "@/lib/bridge";
import { useToast } from "@/lib/toast";
import type { MailAccount, MailProvider } from "@/lib/types";

export default function MailPage() {
  const toast = useToast();
  const [accts, setAccts] = useState<MailAccount[] | null>(null), [sel, setSel] = useState<MailProvider>("google"), [busy, setBusy] = useState(false);
  const refresh = useCallback(() => api<MailAccount[]>("mail.status").then(setAccts).catch(toast), [toast]);
  useEffect(() => { void refresh(); }, [refresh]);

  const acct = accts?.find((a) => a.id === sel);
  const connect = async () => {
    setBusy(true);
    try { await api("mail.connect", { provider: sel }); await refresh(); } catch (e) { toast(e); } finally { setBusy(false); }
  };
  const out = () => api("mail.disconnect", { provider: sel }).then(refresh).catch(toast);

  return (
    <Page fit title="Mail" actions={
      <>
        {accts?.map((a) => (
          <button key={a.id} onClick={() => setSel(a.id)} aria-pressed={a.id === sel} className={chip(a.id === sel)}>
            {a.name} {a.connected && <Tag tone="ok">on</Tag>}
          </button>
        ))}
        {acct?.connected && <Button onClick={() => void out()}>Sign out {acct.email}</Button>}
      </>}>
      {!acct ? <Empty>Loading…</Empty>
        : !acct.configured ? <Setup acct={acct} onDone={() => void refresh()} />
        : !acct.connected ? (
          <Empty title={`Sign in to ${acct.name}`} action={<Button kind="primary" disabled={busy} onClick={() => void connect()}>{busy ? "Waiting for your browser…" : `Sign in with ${acct.id === "google" ? "Google" : "Microsoft"}`}</Button>}>
            Your browser opens to approve access, then NOVA shows your mail here. The password never touches NOVA.
          </Empty>)
        : <MailApp key={acct.id} acct={acct} onReconnect={() => void connect()} />}
    </Page>
  );
}
