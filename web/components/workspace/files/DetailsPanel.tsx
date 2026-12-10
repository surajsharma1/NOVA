"use client";
import { useEffect, useState } from "react";
import { Empty } from "@/components/ui";
import { api } from "@/lib/bridge";
import { useToast } from "@/lib/toast";
import { bytes, type DriveDetails, type DriveFile } from "@/lib/workspace";
import { fileIcon, when } from "./util";

export function DetailsPanel({ file, onClose }: { file: DriveFile; onClose: () => void }) {
  const toast = useToast();
  const [d, setD] = useState<DriveDetails | null>(null);
  useEffect(() => {
    setD(null);
    void api<DriveDetails>("files.get", { provider: "google", id: file.id }).then(setD).catch((e) => { toast(e); onClose(); });
  }, [file.id, toast, onClose]);
  const rows: [string, string][] = d ? [["Type", d.kind === "file" ? d.mime ?? "File" : d.kind], ["Owner", d.owner ?? ""], ["Location", d.location], ["Size", bytes(d.size) || "—"],
    ["Modified", `${when(d.modified)}${d.modifiedBy ? ` by ${d.modifiedBy}` : ""}`], ["Created", when(d.created)], ["Shared", d.shared ? "Yes" : "No"]] : [];
  return (
    <aside className="glass grid content-start gap-3 rounded-card p-4" aria-label="File details">
      <div className="flex items-center gap-2"><span className="text-[22px]" aria-hidden>{fileIcon(file)}</span><h3 className="min-w-0 flex-1 break-words text-[15px] font-semibold">{file.name}</h3><button className="text-muted hover:text-ink" aria-label="Close details" onClick={onClose}>✕</button></div>
      {!d ? <Empty>Loading…</Empty> : (
        <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1.5 text-[13px]">
          {rows.map(([k, v]) => <div key={k} className="contents"><dt className="text-muted">{k}</dt><dd className="break-words">{v}</dd></div>)}
          {d.description && <div className="contents"><dt className="text-muted">About</dt><dd className="break-words">{d.description}</dd></div>}
        </dl>
      )}
    </aside>
  );
}
