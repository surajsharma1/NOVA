"use client";
import { useEffect, useState } from "react";
import { Assistant } from "@/components/Assistant";
import { NovaChat } from "@/components/assistant/NovaChat";
import { AssistantSettings } from "@/components/AssistantSettings";
import { Page, chip } from "@/components/ui";

export default function AssistantPage() {
  const [tab, setTab] = useState<"nova" | "call" | "setup">("nova");
  useEffect(() => { if (window.location.hash === "#settings") setTab("setup"); }, []);
  return (
    <Page title="Assistant" fit={tab !== "setup"} actions={
      <div className="flex gap-1.5">
        {(["nova", "call", "setup"] as const).map((t) => (
          <button key={t} onClick={() => setTab(t)} className={chip(tab === t)}>
            {t === "nova" ? "Nova" : t === "call" ? "Call helper" : "Settings"}</button>
        ))}
      </div>}>
      <div className={`${tab !== "setup" ? "h-full" : "scroll-fade h-full overflow-y-auto pb-10"}`}>{tab === "nova" ? <NovaChat /> : tab === "call" ? <Assistant /> : <AssistantSettings />}</div>
    </Page>
  );
}
