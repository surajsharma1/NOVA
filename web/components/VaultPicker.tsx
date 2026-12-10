"use client";
import { useEffect, useState, type ReactNode } from "react";
import { api } from "@/lib/bridge";
import type { VaultStatus } from "@/lib/types";
import { FolderPicker } from "./FolderPicker";
import { Icon } from "./VaultIcons";
import { passwordStrength } from "./vaultUtils";
import { GlassScene, PANE } from "./GlassScene";

type View = "list" | "create" | "add";
type Found = { folder: string; name: string };

const pill = "inline-flex h-10 cursor-pointer items-center justify-center gap-2 rounded-full border border-[#e9e2d0]/22 bg-white/[0.04] px-5 text-[13px] font-semibold tracking-wide text-[#e6dec8] hover:border-[#b8934d]/60 hover:bg-[#b8934d]/15 disabled:cursor-default disabled:opacity-40";
const primary = "!border-[#b8934d]/70 !bg-[#b8934d]/25 !text-[#f6e6b8] hover:!bg-[#b8934d]/40";
const field = "h-11 w-full rounded-xl border border-[#e9e2d0]/20 bg-black/45 px-4 text-[15px] text-[#f1ead8] placeholder:text-[#8f8873] focus:border-[#b8934d]/70";
const PICKER_Z = "z-[70]";

const stateText = (v: VaultStatus) => (v.mounted ? "Unlocked" : !v.exists ? "Folder not found" : "Locked");
const slug = (s: string) => s.trim().replace(/[\\/\0]+/g, "-").replace(/^\.+/, "").slice(0, 60) || "Private vault";

/** Every private vault, with the ways to make or add another. Each vault has its own password. */
export function VaultPicker({ vaults, startView, onOpen, onCreated, onChanged, onClose }: {
  vaults: VaultStatus[]; startView: View; onOpen: (id: string) => void; onCreated: (v: VaultStatus, password: string) => void; onChanged: () => void; onClose: () => void;
}) {
  const [view, setView] = useState<View>(startView);
  useEffect(() => { setView(startView); }, [startView]);
  return (
    <GlassScene tone="water" dim={0.1}>
    <div className="absolute inset-0 z-10 overflow-auto">
      <div className="mx-auto flex min-h-full w-[min(760px,92vw)] flex-col justify-center gap-6 py-10">
        <div className="flex items-center gap-3">
          <Icon name="shield" size={26} className="text-[#c9a45c]" />
          <h1 className="flex-1 text-[20px] font-bold uppercase tracking-[0.28em] text-[#e6dec8]">Private vaults</h1>
          <button className="cursor-pointer text-[13px] font-semibold uppercase tracking-[0.2em] text-[#b8b19c] hover:text-white" onClick={onClose}>Close · Esc</button>
        </div>
        {view === "list" && <List vaults={vaults} onOpen={onOpen} onChanged={onChanged} onNew={() => setView("create")} onAdd={() => setView("add")} />}
        {view === "create" && <Create first={vaults.length === 0} onBack={vaults.length ? () => setView("list") : undefined} onSwitchAdd={() => setView("add")} onCreated={onCreated} />}
        {view === "add" && <Add onBack={() => setView(vaults.length ? "list" : "create")} onAdded={(v) => { onChanged(); onOpen(v.id); }} />}
      </div>
    </div>
    </GlassScene>
  );
}

function List({ vaults, onOpen, onChanged, onNew, onAdd }: { vaults: VaultStatus[]; onOpen: (id: string) => void; onChanged: () => void; onNew: () => void; onAdd: () => void }) {
  const [rename, setRename] = useState<{ id: string; value: string } | null>(null);
  const [removing, setRemoving] = useState<string | null>(null);
  const [err, setErr] = useState("");
  const run = (p: Promise<unknown>) => p.then(() => { setErr(""); setRename(null); setRemoving(null); onChanged(); }).catch((e) => setErr(e.message));
  return (
    <>
      <ul className="grid gap-3 sm:grid-cols-2">
        {vaults.map((v) => (
          <li key={v.id} {...PANE} className="group relative rounded-[26px] p-5 border border-white/25 bg-white/[0.025] shadow-[0_8px_30px_rgba(0,0,0,.28)] backdrop-blur-[2px]">
            {rename?.id === v.id ? (
              <form className="flex gap-2" onSubmit={(e) => { e.preventDefault(); void run(api("vault.rename", { id: v.id, name: rename.value })); }}>
                <input autoFocus className={`${field} !h-9`} value={rename.value} maxLength={60} aria-label="Vault name" onChange={(e) => setRename({ id: v.id, value: e.target.value })} onKeyDown={(e) => e.key === "Escape" && (e.stopPropagation(), setRename(null))} />
                <button className={`${pill} !h-9 !px-4`} type="submit">Save</button>
              </form>
            ) : (
              <button className="block w-full cursor-pointer text-left" onClick={() => onOpen(v.id)} aria-label={`Open ${v.name}`}>
                <span className="flex items-center gap-3">
                  <span className={`grid h-11 w-11 shrink-0 place-items-center rounded-xl ${v.mounted ? "bg-[#9be8b4]/15 text-[#9be8b4]" : "bg-[#b8934d]/15 text-[#c9a45c]"}`}><Icon name={v.mounted ? "grid" : "lock"} size={22} /></span>
                  <span className="min-w-0 flex-1"><span className="block truncate text-[16px] font-semibold text-[#f1ead8]">{v.name}</span>
                    <span className="block text-[12px] text-[#a39c88]">{v.kind === "nova" ? "Encrypted by NOVA" : "CryFS vault"} · <span className={v.mounted ? "text-[#9be8b4]" : ""}>{stateText(v)}</span></span></span>
                </span>
                <span className="mt-3 block truncate text-[11.5px] text-[#7f796a]" title={v.vault}>{v.vault}</span>
              </button>
            )}
            <div className="mt-3 flex items-center gap-4 text-[12px] font-semibold uppercase tracking-[0.14em] text-[#a39c88]">
              {removing === v.id ? (
                <span className="flex items-center gap-3 normal-case tracking-normal text-[#ffb3ba]">Remove from this list? Your data stays where it is.
                  <button className="cursor-pointer font-bold uppercase tracking-[0.14em] hover:text-white" onClick={() => void run(api("vault.remove", { id: v.id }))}>Remove</button>
                  <button className="cursor-pointer uppercase tracking-[0.14em] hover:text-white" onClick={() => setRemoving(null)}>Keep</button></span>
              ) : (<>
                <button className="cursor-pointer hover:text-white" onClick={() => setRename({ id: v.id, value: v.name })}>Rename</button>
                <button className="cursor-pointer hover:text-white" onClick={() => setRemoving(v.id)}>Remove</button>
              </>)}
            </div>
          </li>
        ))}
      </ul>
      {err && <p role="alert" className="text-[14px] font-semibold text-[#ff8a94]">{err}</p>}
      <div className="flex flex-wrap gap-3">
        <button className={`${pill} ${primary}`} onClick={onNew}><Icon name="plus" />New encrypted vault</button>
        <button className={pill} onClick={onAdd}><Icon name="folder" />Add an existing CryFS vault</button>
      </div>
    </>
  );
}

function Create({ first, onBack, onSwitchAdd, onCreated }: { first: boolean; onBack?: () => void; onSwitchAdd: () => void; onCreated: (v: VaultStatus, password: string) => void }) {
  const [name, setName] = useState(first ? "My private vault" : "");
  const [pw, setPw] = useState("");
  const [again, setAgain] = useState("");
  const [parent, setParent] = useState("");
  const [pick, setPick] = useState(false);
  const [ack, setAck] = useState(false);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const strength = passwordStrength(pw);
  const mismatch = again.length > 0 && again !== pw;
  const ready = name.trim() && pw.length >= 8 && pw === again && ack && !busy;
  const submit = () => {
    if (!ready) return;
    const value = pw;
    setBusy(true); setErr("");
    api<VaultStatus>("vault.create", { name, folder: parent ? `${parent.replace(/\/$/, "")}/${slug(name)}` : "", password: value })
      .then((v) => { setPw(""); setAgain(""); onCreated(v, value); })
      .catch((e) => setErr(e.message)).finally(() => setBusy(false));
  };
  return (
    <form {...PANE} className="grid gap-5 rounded-[28px] p-7 border border-white/25 bg-white/[0.025] shadow-[0_8px_30px_rgba(0,0,0,.28)] backdrop-blur-[2px]" autoComplete="off" onSubmit={(e) => { e.preventDefault(); submit(); }}>
      <div>
        <h2 className="text-[18px] font-bold text-[#f1ead8]">{first ? "Create your first private vault" : "New encrypted vault"}</h2>
        <p className="mt-1 text-[13.5px] leading-relaxed text-[#a39c88]">Files you add are encrypted with AES-256 before they are written to disk, and their names and folders are hidden too. Nothing needs to be installed.</p>
      </div>
      <Row label="Name"><input className={field} value={name} maxLength={60} onChange={(e) => setName(e.target.value)} placeholder="e.g. Taxes, Family, Work" autoFocus /></Row>
      <Row label="Password">
        <input className={field} type="password" autoComplete="new-password" value={pw} onChange={(e) => setPw(e.target.value)} placeholder="At least 8 characters. A few random words is best" />
        <div className="mt-2 flex items-center gap-3" aria-live="polite">
          <span className="flex flex-1 gap-1.5">{[0, 1, 2, 3].map((n) => <span key={n} className={`h-1.5 flex-1 rounded-full ${pw && n <= strength.score ? ["bg-[#ff6b78]", "bg-[#ffb020]", "bg-[#b6d86a]", "bg-[#35e07a]"][strength.score] : "bg-white/10"}`} />)}</span>
          <span className="w-16 text-right text-[12px] text-[#a39c88]">{strength.label}</span>
        </div>
      </Row>
      <Row label="Repeat password">
        <input className={`${field} ${mismatch ? "!border-[#ff6b78]/70" : ""}`} type="password" autoComplete="new-password" value={again} onChange={(e) => setAgain(e.target.value)} />
        {mismatch && <p className="mt-1 text-[12px] text-[#ff8a94]">The passwords don’t match yet.</p>}
      </Row>
      <Row label="Where it is stored" plain>
        <div className="flex items-center gap-2">
          <p className="min-w-0 flex-1 truncate rounded-xl border border-[#e9e2d0]/12 bg-black/30 px-4 py-2.5 text-[13px] text-[#a39c88]" title={parent}>{parent ? `${parent}/${slug(name)}` : "Inside NOVA’s own data folder (default)"}</p>
          <button type="button" className={pill} onClick={() => setPick(true)}>Choose folder…</button>
          {parent && <button type="button" className="cursor-pointer text-[12px] text-[#a39c88] hover:text-white" onClick={() => setParent("")}>Reset</button>}
        </div>
        <p className="mt-1 text-[12px] text-[#7f796a]">Pick a drive or cloud-synced folder if you want the encrypted vault backed up; it is safe to copy.</p>
      </Row>
      <label className="flex cursor-pointer items-start gap-3 rounded-xl border border-[#ffb020]/25 bg-[#ffb020]/[0.06] p-4 text-[13.5px] leading-relaxed text-[#e6d3a8]">
        <input type="checkbox" className="mt-1" checked={ack} onChange={(e) => setAck(e.target.checked)} />
        <span><b>I understand there is no way to recover this password.</b> NOVA never stores it. If it is forgotten, the files inside cannot be opened by anyone.</span>
      </label>
      {err && <p role="alert" className="text-[14px] font-semibold text-[#ff8a94]">{err}</p>}
      <div className="flex flex-wrap items-center gap-3">
        <button type="submit" className={`${pill} ${primary}`} disabled={!ready}>{busy ? "Creating…" : "Create and unlock"}</button>
        {onBack && <button type="button" className={pill} onClick={onBack}>Back</button>}
        <button type="button" className="ml-auto cursor-pointer text-[12.5px] text-[#a39c88] hover:text-white" onClick={onSwitchAdd}>I already have a CryFS vault</button>
      </div>
      <FolderPicker open={pick} z={PICKER_Z} title="Where should the vault folder go?" pickLabel="Store the vault here" onClose={() => setPick(false)} onPick={(p) => { setParent(p); setPick(false); }} />
    </form>
  );
}

function Add({ onBack, onAdded }: { onBack: () => void; onAdded: (v: VaultStatus) => void }) {
  const [found, setFound] = useState<Found[] | null>(null);
  const [scanning, setScanning] = useState(false);
  const [pick, setPick] = useState(false);
  const [err, setErr] = useState("");
  const scan = () => { setScanning(true); api<{ found: Found[] }>("vault.discover").then((r) => setFound(r.found)).catch((e) => setErr(e.message)).finally(() => setScanning(false)); };
  useEffect(scan, []);
  const add = (folder: string, name = "") => api<VaultStatus>("vault.addCryfs", { name, folder }).then(onAdded).catch((e) => setErr(e.message));
  return (
    <div {...PANE} className="grid gap-4 rounded-[28px] p-7 border border-white/25 bg-white/[0.025] shadow-[0_8px_30px_rgba(0,0,0,.28)] backdrop-blur-[2px]">
      <div>
        <h2 className="text-[18px] font-bold text-[#f1ead8]">Add an existing CryFS vault</h2>
        <p className="mt-1 text-[13.5px] leading-relaxed text-[#a39c88]">NOVA only opens CryFS vaults you already have; it never creates one or touches its password. You unlock it with its own password.</p>
      </div>
      <div>
        <p className="mb-2 text-[12px] font-bold uppercase tracking-[0.16em] text-[#a39c88]">{scanning ? "Looking on this computer…" : found?.length ? "Found on this computer" : "No other CryFS vault found automatically"}</p>
        <ul className="grid gap-2">
          {found?.map((f) => (
            <li key={f.folder} className="flex items-center gap-3 rounded-xl border border-[#e9e2d0]/12 bg-black/30 px-4 py-3">
              <Icon name="lock" className="text-[#c9a45c]" /><span className="min-w-0 flex-1"><span className="block text-[14px] font-semibold text-[#f1ead8]">{f.name}</span><span className="block truncate text-[12px] text-[#7f796a]">{f.folder}</span></span>
              <button className={`${pill} !h-9`} onClick={() => void add(f.folder, f.name)}>Add</button>
            </li>
          ))}
        </ul>
      </div>
      {err && <p role="alert" className="text-[14px] font-semibold text-[#ff8a94]">{err}</p>}
      <div className="flex flex-wrap gap-3">
        <button className={pill} onClick={() => setPick(true)}><Icon name="folder" />Choose the vault folder…</button>
        <button className={pill} onClick={scan} disabled={scanning}>Search again</button>
        <button className={pill} onClick={onBack}>Back</button>
      </div>
      <FolderPicker open={pick} z={PICKER_Z} title="Choose the encrypted CryFS folder (it holds cryfs.config)" pickLabel="This is the vault folder" onClose={() => setPick(false)} onPick={(p) => { setPick(false); void add(p); }} />
    </div>
  );
}

function Row({ label, children, plain = false }: { label: string; children: ReactNode; plain?: boolean }) {
  const Tag = plain ? "div" : "label";     // a <label> around buttons would forward label clicks to the first button
  return <Tag className="grid gap-1.5"><span className="text-[12px] font-bold uppercase tracking-[0.16em] text-[#a39c88]">{label}</span>{children}</Tag>;
}
