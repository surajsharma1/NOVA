"use client";
import type { DImage } from "@/lib/types";
import { Button } from "../Button";
import { Empty, Tag } from "../ui";

export function ImagesTable({ images, busyId, onRemove }: { images: DImage[]; busyId: string | null; onRemove: (i: DImage) => void }) {
  return (
    <div className="overflow-hidden rounded-btn border border-line/60">
      {images.length === 0 && <Empty title="No images found">Images you pull or build will appear here.</Empty>}
      {images.map((i) => (
        <div key={i.id + i.tag + i.repo} className="grid grid-cols-[minmax(0,2fr)_110px_110px_100px_auto] items-center gap-3 border-t border-line/50 px-3 py-2 first:border-t-0 hover:bg-raised/40">
          <div className="min-w-0"><div className="truncate font-medium">{i.dangling ? "(unnamed image)" : `${i.repo}:${i.tag}`}</div><div className="font-mono text-[11px] text-muted">{i.id}</div></div>
          <div className="text-[13px]">{i.size}</div><div className="text-[12px] text-muted">{i.created}</div>
          <div>{i.usedBy > 0 ? <Tag tone="ok">used by {i.usedBy}</Tag> : <Tag>unused</Tag>}</div>
          <div className="flex justify-end"><Button kind="danger" className="!h-8 !px-2.5 !text-[12px]" disabled={busyId === i.id} onClick={() => onRemove(i)}>Remove</Button></div>
        </div>
      ))}
    </div>
  );
}
