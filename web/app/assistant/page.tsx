"use client";
import { useState } from "react";
import { Assistant } from "@/components/Assistant";
import { AssistantSetup } from "@/components/AssistantSetup";
import { Page } from "@/components/ui";

export default function AssistantPage() {
  const [tab, setTab] = useState<"chat" | "setup">("chat");
  return (
    <Page title="Assistant" fit={tab === "chat"} actions={
      <div className="flex gap-1.5">
        {(["chat", "setup"] as const).map((t) => (
          <button key={t} onClick={() => setTab(t)} className={`cursor-pointer rounded-btn border px-4 py-1.5 transition-colors duration-150 ${tab === t ? "border-accent bg-accent/20" : "border-line hover:bg-raised"}`}>
            {t === "chat" ? "Chat" : "Setup"}</button>
        ))}
      </div>}>
      <div className={`mx-auto max-w-3xl ${tab === "chat" ? "h-full" : "scroll-fade h-full overflow-y-auto pb-10"}`}>{tab === "chat" ? <Assistant /> : <AssistantSetup />}</div>
    </Page>
  );
}
