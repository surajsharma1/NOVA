"use client";
import type { VaultItem, VaultKind, VaultPreview } from "@/lib/types";
import { Icon } from "./VaultIcons";
import { fmtDate, fmtSize } from "./vaultUtils";

/** Right-hand side of the vault browser: what is selected (details + a preview of text and images). */
export function VaultPreviewPane({ items, preview, kind, onOpen }: { items: VaultItem[]; preview: VaultPreview | null; kind: VaultKind; onOpen: (i: VaultItem) => void }) {
  if (items.length === 0) {
    return <Hint icon="shield" title="Nothing selected" text="Pick a file to see what it is. Double-click opens it; folders open in place." />;
  }
  if (items.length > 1) {
    const bytes = items.reduce((n, i) => n + i.size, 0);
    return <Hint icon="file" title={`${items.length} items selected`} text={`${bytes ? fmtSize(bytes) + " in files. " : ""}Export, delete or clear the selection.`} />;
  }
  const item = items[0];
  return (
    <div className="flex h-full min-h-0 flex-col gap-3">
      <div className="flex items-start gap-3">
        <Icon name={item.dir ? "folder" : item.kind === "image" ? "image" : "file"} size={26} className="mt-0.5 text-[#c9a45c]" />
        <div className="min-w-0 flex-1">
          <p className="break-words text-[15px] font-semibold text-[#f1ead8]">{item.name}</p>
          <p className="text-[12px] text-[#a39c88]">{item.dir ? "Folder" : fmtSize(item.size)}{item.mtime ? ` · ${fmtDate(item.mtime)}` : ""}</p>
        </div>
        {!item.dir && (
          <button className="shrink-0 cursor-pointer rounded-full border border-[#e9e2d0]/20 px-3 py-1 text-[12px] font-semibold text-[#e6dec8] hover:border-[#b8934d]/60 hover:bg-[#b8934d]/15"
            onClick={() => onOpen(item)}
            title={kind === "nova" ? "Opens a temporary decrypted copy in your default app. Edits are saved back into the vault when it locks." : "Opens the file in your default app"}>
            <Icon name="external" size={13} className="mr-1.5 inline" />Open in app
          </button>
        )}
      </div>
      <div className="min-h-0 flex-1 overflow-auto rounded-xl border border-[#e9e2d0]/10 bg-black/30 p-3 text-[13.5px] text-[#ddd5c0]">
        {item.dir && <p className="text-[#a39c88]">Double-click to open this folder.</p>}
        {!item.dir && !preview && <p className="text-[#a39c88]">Decrypting preview…</p>}
        {preview?.kind === "image" && <img src={preview.dataUrl} alt={preview.name} className="mx-auto max-h-full max-w-full object-contain" />}
        {preview?.kind === "video" && <video key={preview.url} src={preview.url} controls playsInline className="mx-auto max-h-full max-w-full rounded-lg" />}
        {preview?.kind === "audio" && <audio key={preview.url} src={preview.url} controls className="w-full" />}
        {preview?.kind === "pdf" && <iframe key={preview.url} src={preview.url} title={preview.name} className="h-full min-h-[320px] w-full rounded-lg bg-white" />}
        {preview?.kind === "text" && <pre className="whitespace-pre-wrap break-words font-mono text-[12.5px] leading-relaxed">{preview.text}{preview.truncated ? "\n\n… (preview truncated)" : ""}</pre>}
        {preview?.kind === "none" && <p className="text-[#a39c88]">{preview.reason}</p>}
      </div>
    </div>
  );
}

function Hint({ icon, title, text }: { icon: "shield" | "file"; title: string; text: string }) {
  return (
    <div className="grid h-full place-items-center text-center">
      <div className="max-w-[280px]">
        <Icon name={icon} size={30} className="mx-auto text-[#b8934d]/70" />
        <p className="mt-3 text-[15px] font-semibold text-[#e6dec8]">{title}</p>
        <p className="mt-1 text-[13px] leading-relaxed text-[#a39c88]">{text}</p>
      </div>
    </div>
  );
}
