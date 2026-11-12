"use client";
import { useEffect, useState } from "react";
import { api } from "@/lib/bridge";
import type { DDetails } from "@/lib/types";
import { Button } from "../Button";
import { Tag } from "../ui";

const Row = ({ k, v }: { k: string; v: React.ReactNode }) => (
  <div className="grid grid-cols-[130px_1fr] gap-3 border-b border-line/40 py-1.5 text-[13px]"><span className="text-muted">{k}</span><span className="break-all">{v || "—"}</span></div>
);

export function DetailsDialog({ name, onClose }: { name: string; onClose: () => void }) {
  const [d, setD] = useState<DDetails | null>(null);
  const [err, setErr] = useState("");
  useEffect(() => { api<DDetails>("docker.inspect", { id: name }).then(setD).catch((e) => setErr(e.message)); }, [name]);
  useEffect(() => {
    const esc = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", esc);
    return () => window.removeEventListener("keydown", esc);
  }, [onClose]);
  return (
    <div className="fixed inset-0 z-40 grid place-items-center bg-black/70 p-6" onClick={onClose}>
      <div className="glass max-h-[85vh] w-full max-w-2xl overflow-y-auto rounded-card p-5" onClick={(e) => e.stopPropagation()}>
        <div className="mb-3 flex items-center gap-3"><h2 className="flex-1 text-[16px] font-semibold">{name}</h2><Button className="!h-9" onClick={onClose}>Close</Button></div>
        {err && <p className="text-danger">{err}</p>}
        {!d && !err && <p className="text-muted">Loading…</p>}
        {d && (<>
          <Row k="Image" v={d.image} /><Row k="State" v={<span>{d.state} {d.health && <Tag tone={d.health === "healthy" ? "ok" : "danger"}>{d.health}</Tag>}</span>} />
          <Row k="Started" v={d.startedAt} /><Row k="Created" v={d.created} /><Row k="Command" v={d.command} /><Row k="Working folder" v={d.workdir} />
          <Row k="Restart policy" v={`${d.restartPolicy || "none"} (restarted ${d.restarts}×)`} />
          <Row k="Ports" v={d.ports.map((p) => `${p.host} → ${p.container}`).join(", ")} />
          <Row k="Networks" v={d.networks.map((n) => `${n.name} (${n.ip})`).join(", ")} />
          <h3 className="mb-1 mt-4 font-semibold">Storage</h3>
          {d.mounts.length === 0 && <p className="text-[13px] text-muted">No mounted storage.</p>}
          {d.mounts.map((m, i) => <Row key={i} k={m.type + (m.rw ? "" : " (read-only)")} v={`${m.source} → ${m.target}`} />)}
          <h3 className="mb-1 mt-4 font-semibold">Environment variables ({d.envNames.length})</h3>
          <p className="text-[12px] text-muted">Names only — values are hidden because they often contain passwords.</p>
          <div className="mt-1 flex flex-wrap gap-1.5">{d.envNames.map((n) => <Tag key={n}>{n}</Tag>)}</div>
        </>)}
      </div>
    </div>
  );
}
