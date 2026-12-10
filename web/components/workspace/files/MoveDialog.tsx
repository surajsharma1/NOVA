"use client";
import { useEffect, useState } from "react";
import { Button } from "@/components/Button";
import { Empty, itemCls } from "@/components/ui";
import { api } from "@/lib/bridge";
import { useToast } from "@/lib/toast";
import type { DriveFile } from "@/lib/workspace";
import { Modal } from "./Modal";

/** Folder picker: browse My Drive folders and choose where to move the file. */
export function MoveDialog({ file, onMove, onClose }: { file: DriveFile; onMove: (folderId: string) => void; onClose: () => void }) {
  const toast = useToast();
  const [trail, setTrail] = useState<{ id: string; name: string }[]>([]), [rows, setRows] = useState<DriveFile[] | null>(null);
  const here = trail.at(-1)?.id ?? "";
  useEffect(() => {
    setRows(null);
    void api<{ files: DriveFile[] }>("files.list", { provider: "google", folder: here, kind: "folders", scope: "mydrive" }).then((r) => setRows(r.files.filter((f) => f.id !== file.id))).catch((e) => { setRows([]); toast(e); });
  }, [here, file.id, toast]);
  return (
    <Modal title={`Move "${file.name}"`} onClose={onClose} wide>
      <nav className="mb-2 flex flex-wrap items-center gap-1 text-[13px]" aria-label="Destination">
        <button className="text-accent hover:underline" onClick={() => setTrail([])}>My Drive</button>
        {trail.map((t, i) => <span key={t.id}> › <button className="text-accent hover:underline" onClick={() => setTrail(trail.slice(0, i + 1))}>{t.name}</button></span>)}
      </nav>
      <div className="max-h-[40vh] overflow-y-auto">
        {rows === null ? <Empty>Loading…</Empty> : rows.length === 0 ? <Empty>No folders here</Empty> : (
          <ul className="grid gap-1">{rows.map((f) => <li key={f.id}><button className={`${itemCls} w-full text-left`} onClick={() => setTrail([...trail, { id: f.id, name: f.name }])}><span aria-hidden>📁</span><span className="truncate">{f.name}</span></button></li>)}</ul>
        )}
      </div>
      <div className="mt-4 flex justify-end gap-2"><Button onClick={onClose}>Cancel</Button><Button kind="primary" onClick={() => onMove(here)}>Move here</Button></div>
    </Modal>
  );
}
