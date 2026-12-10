"use client";
import { useCallback, useEffect, useState } from "react";
import { Button } from "@/components/Button";
import { Empty, Tag, inputCls } from "@/components/ui";
import { api } from "@/lib/bridge";
import { useNotify, useToast } from "@/lib/toast";
import type { DriveFile, DrivePermissions } from "@/lib/workspace";
import { Modal } from "./Modal";

const ROLES = [["reader", "Viewer"], ["commenter", "Commenter"], ["writer", "Editor"]] as const;
const selectCls = `${inputCls} !w-auto min-w-[110px]`;

export function ShareDialog({ file, onClose }: { file: DriveFile; onClose: () => void }) {
  const toast = useToast(), notify = useNotify();
  const [perm, setPerm] = useState<DrivePermissions | null>(null), [email, setEmail] = useState(""), [role, setRole] = useState("reader"), [busy, setBusy] = useState(false);
  const load = useCallback(() => api<DrivePermissions>("files.permissions", { provider: "google", id: file.id }).then(setPerm).catch((e) => { toast(e); onClose(); }), [file.id, toast, onClose]);
  useEffect(() => { void load(); }, [load]);
  const run = async (fn: () => Promise<unknown>, done = "") => { setBusy(true); try { await fn(); if (done) notify(done); await load(); } catch (e) { toast(e); } finally { setBusy(false); } };
  const call = (method: string, extra: object) => api(method, { provider: "google", id: file.id, ...extra });

  const copyLink = async () => {
    if (!perm?.link) return;
    try { await navigator.clipboard.writeText(perm.link); notify("Link copied"); } catch { notify(perm.link); }
  };
  return (
    <Modal title={`Share "${file.name}"`} onClose={onClose} wide>
      {!perm ? <Empty>Loading…</Empty> : (
        <div className="grid gap-4">
          <form className="flex flex-wrap gap-2" onSubmit={(e) => { e.preventDefault(); if (email.trim()) void run(() => call("files.share", { email: email.trim(), role }), "Invitation sent").then(() => setEmail("")); }}>
            <input className={`${inputCls} min-w-0 flex-1`} type="email" value={email} onChange={(e) => setEmail(e.target.value)} placeholder="Add people by email" aria-label="Email address" />
            <select className={selectCls} value={role} onChange={(e) => setRole(e.target.value)} aria-label="Permission">{ROLES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select>
            <Button kind="primary" type="submit" disabled={busy || !email.trim()}>Share</Button>
          </form>
          <section aria-label="People with access" className="grid gap-1.5">
            <h3 className="text-[12px] text-muted">People with access</h3>
            {perm.people.length === 0 && <p className="text-[13px] text-muted">Only you</p>}
            {perm.people.map((p) => (
              <div key={p.id} className="flex items-center gap-2 text-[13px]">
                <span className="min-w-0 flex-1 truncate">{p.name || p.email}{p.name && <span className="ml-1 text-muted">{p.email}</span>}</span>
                {p.role === "owner" ? <Tag>Owner</Tag> : (
                  <>
                    <select className={selectCls} value={p.role} aria-label={`Permission for ${p.email}`} disabled={busy} onChange={(e) => void run(() => call("files.setRole", { permissionId: p.id, role: e.target.value }))}>
                      {ROLES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
                    </select>
                    <button className="text-danger hover:underline" disabled={busy} onClick={() => void run(() => call("files.unshare", { permissionId: p.id }), "Access removed")}>Remove</button>
                  </>
                )}
              </div>
            ))}
          </section>
          <section aria-label="General access" className="grid gap-2">
            <h3 className="text-[12px] text-muted">General access</h3>
            <div className="flex flex-wrap items-center gap-2">
              <select className={selectCls} value={perm.general} disabled={busy} aria-label="General access" onChange={(e) => void run(() => call("files.setAccess", { access: e.target.value, role: perm.generalRole }), "Access updated")}>
                <option value="restricted">Restricted</option><option value="anyone">Anyone with the link</option>
              </select>
              {perm.general === "anyone" && (
                <select className={selectCls} value={perm.generalRole} disabled={busy} aria-label="Link permission" onChange={(e) => void run(() => call("files.setAccess", { access: "anyone", role: e.target.value }), "Access updated")}>
                  {ROLES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
                </select>
              )}
            </div>
            <p className="text-[12px] text-muted">{perm.general === "anyone" ? "Anyone on the internet with the link can open this." : "Only people added above can open this."}</p>
          </section>
          <div className="flex justify-between gap-2"><Button onClick={() => void copyLink()} disabled={!perm.link}>Copy link</Button><Button kind="primary" onClick={onClose}>Done</Button></div>
        </div>
      )}
    </Modal>
  );
}
