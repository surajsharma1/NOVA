"use client";
import { useCallback, useEffect, useState } from "react";
import { api } from "@/lib/bridge";
import { useNotify, useToast } from "@/lib/toast";
import type { VaultStatus } from "@/lib/types";
import { Button } from "./Button";
import { FolderPicker } from "./FolderPicker";
import { Label, inputCls } from "./ui";

/** Settings > Private vaults: where each vault lives. (Making, opening and removing vaults happens on the vault screen itself.) */
export function VaultSettings() {
  const toast = useToast(), notify = useNotify();
  const [vaults, setVaults] = useState<VaultStatus[] | null>(null);
  const [pick, setPick] = useState<{ id: string; field: "vault" | "mount" } | null>(null);
  const load = useCallback(() => api<{ vaults: VaultStatus[] }>("vault.list").then((r) => setVaults(r.vaults)).catch(() => {}), []);
  useEffect(() => { void load(); }, [load]);
  if (!vaults || vaults.length === 0) return null;

  const save = async (v: VaultStatus, folder: string, mount: string) => {
    try { await api("vault.setLocation", { id: v.id, vault: folder, mount }); notify("Saved"); void load(); } catch (e) { toast(e); }
  };
  const target = vaults.find((v) => v.id === pick?.id);

  return (
    <section className="glass grid gap-4 rounded-card p-5">
      <h2 className="text-[16px] font-semibold">Private vaults</h2>
      {vaults.map((v) => (
        <div key={v.id} className="grid gap-2 rounded-xl border border-white/10 p-3">
          <p className="text-[14px] font-medium">{v.name} <span className="text-[12px] text-muted">· {v.kind === "nova" ? "encrypted by NOVA" : "CryFS"} · {v.mounted ? "unlocked" : "locked"}</span></p>
          {v.kind === "nova" ? (
            <p className="break-all text-[12px] text-muted">Stored in {v.vault}. The folder is encrypted and safe to copy or back up.</p>
          ) : (<>
            {([["vault", "Encrypted data folder (the CryFS vault)", v.vault], ["mount", "Decrypted mount folder", v.mount]] as const).map(([k, label, val]) => (
              <Label key={k} text={label}>
                <div className="flex gap-2">
                  <input className={inputCls} readOnly value={val} />
                  <Button onClick={() => setPick({ id: v.id, field: k })} disabled={v.mounted}>Choose…</Button>
                </div>
              </Label>
            ))}
            <p className="text-[12px] text-muted">{v.mounted ? "Lock the vault before changing its location. " : ""}NOVA never creates a CryFS vault or touches its password.</p>
          </>)}
        </div>
      ))}
      <FolderPicker open={!!pick && !!target} start={pick?.field === "mount" ? target?.mount : target?.vault} title={pick?.field === "vault" ? "Choose the encrypted CryFS folder" : "Choose the mount folder"}
        onClose={() => setPick(null)} onPick={(path) => { if (target && pick) void save(target, pick.field === "vault" ? path : target.vault, pick.field === "mount" ? path : target.mount); setPick(null); }} />
    </section>
  );
}
