"use client";
import { useState } from "react";
import { Button } from "@/components/Button";
import { Label, inputCls } from "@/components/ui";
import { api } from "@/lib/bridge";
import { useToast } from "@/lib/toast";
import type { MailAccount, MailProvider } from "@/lib/types";

const HELP: Record<MailProvider, { url: string; steps: string }> = {
  google: {
    url: "console.cloud.google.com",
    steps: "Create a project, enable the Gmail API, set up the OAuth consent screen (add yourself as a test user), then create an OAuth client of type “Desktop app” and paste its ID and secret.",
  },
  microsoft: {
    url: "entra.microsoft.com",
    steps: "App registrations → New registration (any account type + personal accounts), add a “Mobile and desktop” redirect of http://localhost, then paste the Application (client) ID. No secret needed.",
  },
};

/** One-time registration of the user's own OAuth app, so mail never passes through anyone else. */
export function Setup({ acct, onDone }: { acct: MailAccount; onDone: () => void }) {
  const toast = useToast();
  const [id, setId] = useState(""), [secret, setSecret] = useState("");
  const help = HELP[acct.id];
  const save = () => api("mail.configure", { provider: acct.id, clientId: id, clientSecret: secret }).then(() => { setId(""); setSecret(""); onDone(); }).catch(toast);
  return (
    <section className="glass mx-auto grid max-w-xl gap-3 rounded-card p-5">
      <h2 className="text-[16px] font-semibold">Set up {acct.name}</h2>
      <p className="text-muted">NOVA signs in with your own app registration, so your mail never passes through anyone else. One-time setup at <b>{help.url}</b>: {help.steps}</p>
      <Label text="Client ID"><input className={inputCls} value={id} onChange={(e) => setId(e.target.value)} autoComplete="off" spellCheck={false} /></Label>
      {acct.needsSecret && <Label text="Client secret"><input className={inputCls} type="password" value={secret} onChange={(e) => setSecret(e.target.value)} autoComplete="off" /></Label>}
      <div className="flex justify-end"><Button kind="primary" onClick={save}>Save</Button></div>
    </section>
  );
}

