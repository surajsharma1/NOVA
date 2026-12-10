"use client";
import { useState } from "react";
import Link from "next/link";
import { Button } from "@/components/Button";
import { CalendarTab } from "@/components/workspace/CalendarTab";
import { ContactsTab } from "@/components/workspace/ContactsTab";
import { DocsTab } from "@/components/workspace/DocsTab";
import { FilesTab } from "@/components/workspace/FilesTab";
import { TasksTab } from "@/components/workspace/TasksTab";
import { Empty, Page, Tag, chip } from "@/components/ui";
import { api } from "@/lib/bridge";
import { useToast } from "@/lib/toast";
import { useAccounts, type AcctId } from "@/lib/workspace";

const TABS = [["calendar", "Calendar"], ["tasks", "Tasks"], ["files", "Files"], ["contacts", "Contacts"], ["docs", "Docs & Sheets"]] as const;
type Tab = (typeof TABS)[number][0];

export default function WorkspacePage() {
  const toast = useToast();
  const { accts, refresh } = useAccounts();
  const [sel, setSel] = useState<AcctId>("google"), [tab, setTab] = useState<Tab>("calendar"), [busy, setBusy] = useState(false);
  const acct = accts?.find((a) => a.id === sel);
  const tabs = TABS.filter(([id]) => id !== "docs" || sel === "google");
  const reconnect = async () => { setBusy(true); try { await api("mail.connect", { provider: sel }); await refresh(); } catch (e) { toast(e); } finally { setBusy(false); } };

  return (
    <Page title="Workspace" actions={accts?.map((a) => (
      <button key={a.id} onClick={() => { setSel(a.id); if (a.id !== "google" && tab === "docs") setTab("calendar"); }} aria-pressed={a.id === sel}
        className={chip(a.id === sel)}>
        {a.id === "google" ? "Google" : "Microsoft"} {a.connected && <Tag tone="ok">on</Tag>}
      </button>
    ))}>
      {!acct ? <Empty>Loading…</Empty> : !acct.connected ? (
        <Empty title={`Sign in to ${acct.id === "google" ? "Google" : "Microsoft"} first`} action={<Link href="/mail/"><Button kind="primary">Go to Mail to sign in</Button></Link>}>
          Calendar, tasks, files and contacts use the same sign-in as Mail.
        </Empty>
      ) : (
        <div className="grid gap-4">
          {acct.needsReconnect && (
            <div role="alert" className="glass flex items-center gap-3 rounded-card p-3">
              <span className="flex-1">NOVA now also needs access to calendar, tasks, files and contacts. Sign in once more to allow it.</span>
              <Button kind="primary" disabled={busy} onClick={() => void reconnect()}>{busy ? "Waiting for your browser…" : "Reconnect"}</Button>
            </div>
          )}
          <div className="flex flex-wrap gap-2" role="tablist">
            {tabs.map(([id, label]) => <button key={id} role="tab" aria-selected={tab === id} onClick={() => setTab(id)} className={chip(tab === id)}>{label}</button>)}
          </div>
          {tab === "calendar" && <CalendarTab provider={sel} />}
          {tab === "tasks" && <TasksTab provider={sel} />}
          {tab === "files" && <FilesTab provider={sel} />}
          {tab === "contacts" && <ContactsTab provider={sel} />}
          {tab === "docs" && sel === "google" && <DocsTab />}
        </div>
      )}
    </Page>
  );
}
