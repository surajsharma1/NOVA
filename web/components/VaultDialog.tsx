"use client";
import { AnimatePresence, motion } from "framer-motion";
import { usePathname } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "@/lib/bridge";
import { isTyping } from "@/lib/shortcuts";
import type { VaultStatus } from "@/lib/types";
import { MissingTool } from "./MissingTool";
import type { DoorPhase } from "./VaultDoor";
import { VaultBrowser } from "./VaultBrowser";
import { VaultPicker } from "./VaultPicker";
import { VaultStage } from "./VaultStage";

// Hidden feature: on Home, type "priti" or hold I + L + U together. Not listed anywhere in the UI.
const WORD = "priti";
const link = "cursor-pointer text-[13px] font-semibold uppercase tracking-[0.2em] hover:text-white disabled:opacity-40";

export function VaultDialog() {
  const path = usePathname();
  const [open, setOpen] = useState(false);
  const [vaults, setVaults] = useState<VaultStatus[] | null>(null);
  const [sel, setSel] = useState<string | null>(null);        // the vault whose door / files are showing
  const [picking, setPicking] = useState(false);              // the list of vaults (or the create form) is showing
  const [busy, setBusy] = useState<"" | "unlock" | "lock">("");
  const [msg, setMsg] = useState("");
  const [door, setDoor] = useState<DoorPhase>("closed");       // what the 3D door is doing
  const [returning, setReturning] = useState(false);          // came back from the files: the door starts open and swings shut
  const [files, setFiles] = useState(false);                  // true once the file browser has taken over from the door
  const wrongTimer = useRef<ReturnType<typeof setTimeout>>(undefined);
  const home = path === "/";
  const st = vaults?.find((v) => v.id === sel) ?? null;

  const refresh = useCallback(() => api<{ vaults: VaultStatus[] }>("vault.list").then((r) => { setVaults(r.vaults); return r.vaults; }).catch((e) => { setMsg(e.message); return null; }), []);

  // triggers (Home only, never while typing in a field)
  useEffect(() => {
    if (!home) return;
    let typed = "", timer: ReturnType<typeof setTimeout>;
    const down = new Set<string>();
    const onDown = (e: KeyboardEvent) => {
      if (isTyping(e.target) || e.ctrlKey || e.metaKey || e.altKey) return;
      const k = e.key.toLowerCase();
      typed = (typed + k).slice(-WORD.length);
      clearTimeout(timer);
      timer = setTimeout(() => { typed = ""; }, 1500);
      down.add(k);
      if (typed === WORD || (down.has("i") && down.has("l") && down.has("u"))) {
        typed = ""; down.clear(); e.preventDefault(); setMsg(""); setOpen(true);
      }
    };
    const onUp = (e: KeyboardEvent) => down.delete(e.key.toLowerCase());
    const clear = () => down.clear();
    window.addEventListener("keydown", onDown);
    window.addEventListener("keyup", onUp);
    window.addEventListener("blur", clear);
    return () => { window.removeEventListener("keydown", onDown); window.removeEventListener("keyup", onUp); window.removeEventListener("blur", clear); clearTimeout(timer); };
  }, [home]);

  const enter = useCallback((v: VaultStatus) => {          // show one vault: its door, or straight to its files if it is already unlocked
    setSel(v.id); setPicking(false); setMsg(""); setDoor("closed"); setReturning(false); setFiles(v.mounted);
  }, []);

  useEffect(() => {
    if (!open) return;
    refresh().then((list) => {
      if (!list) return;
      if (list.length === 1) enter(list[0]);
      else { setSel(null); setPicking(true); }               // none: the create form; several: choose one
    });
    const t = setInterval(refresh, 2000);
    const esc = (e: KeyboardEvent) => e.key === "Escape" && close();
    window.addEventListener("keydown", esc);
    return () => { clearInterval(t); window.removeEventListener("keydown", esc); };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, refresh, enter]);

  function close() {
    clearTimeout(wrongTimer.current);
    setOpen(false); setMsg(""); setDoor("closed"); setReturning(false); setFiles(false); setSel(null); setPicking(false);
  }

  // the password only ever lives in the stage's input; it is handed over here once and not kept
  const unlock = async (value: string, id = sel) => {
    if (!id) return;
    if (!value) { setMsg("Enter your vault password."); return; }
    if (busy) return;
    clearTimeout(wrongTimer.current);
    setBusy("unlock"); setDoor("working"); setMsg("Checking your password… this can take up to a minute for CryFS vaults");
    try {
      const v = await api<VaultStatus>("vault.unlock", { id, password: value });
      setVaults((l) => l?.map((x) => (x.id === v.id ? v : x)) ?? l);
      setMsg(""); setDoor("open");   // the door opens; the file browser takes over when it has finished (onOpened)
    } catch (e) {
      setMsg((e as Error).message);
      setDoor("wrong");
      wrongTimer.current = setTimeout(() => setDoor("closed"), 1400);   // rattle, then rest
    } finally {
      setBusy("");
      void refresh();
    }
  };
  const lock = async () => {
    if (!sel) return;
    setBusy("lock");
    try {
      const v = await api<VaultStatus>("vault.lock", { id: sel });
      setVaults((l) => l?.map((x) => (x.id === v.id ? v : x)) ?? l);
      setMsg(v.notice); setDoor("closed"); setReturning(true); setFiles(false);
    } catch (e) { setMsg((e as Error).message); } finally { setBusy(""); }
  };
  const openFolder = () => sel && api("vault.open", { id: sel }).catch((e) => setMsg(e.message));
  const allVaults = () => { setPicking(true); setFiles(false); setMsg(""); };

  const mounted = !!st?.mounted;
  const inFiles = mounted && files && !picking;
  const wait = st?.waitSeconds ?? 0;
  const working = msg.startsWith("Checking");
  const problem = !st ? "" : !st.installed ? "CryFS is not installed." : !st.exists ? (st.kind === "nova" ? `This vault’s folder is missing: ${st.vault}` : `No vault found in ${st.vault}. Set its location in Settings.`)
    : wait > 0 ? `Too many wrong attempts. Try again in ${wait}s.` : working ? "" : msg || st.notice || (st.state === "error" ? st.error : "");
  const ready = !!st?.installed && !!st.exists && st.state !== "locking";
  const stateWord = !st ? "…" : busy === "unlock" || st.state === "unlocking" ? "unlocking" : busy === "lock" || st.state === "locking" ? "locking" : mounted ? "unlocked" : "locked";

  return (
    <AnimatePresence>
      {open && (
        <motion.div className="fixed inset-0 z-[60]" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} transition={{ duration: 0.25 }}>
          {picking ? (
            <VaultPicker vaults={vaults ?? []} startView={vaults && vaults.length === 0 ? "create" : "list"} onClose={close} onChanged={() => void refresh()}
              onOpen={(id) => { const v = vaults?.find((x) => x.id === id); if (v) enter(v); else void refresh().then((l) => { const f = l?.find((x) => x.id === id); if (f) enter(f); }); }}
              onCreated={(v, pw) => { setVaults((l) => [...(l ?? []), v]); enter(v); void unlock(pw, v.id); }} />
          ) : inFiles && st ? (
            <motion.div initial={{ opacity: 0 }} animate={{ opacity: 1 }} transition={{ duration: 0.6 }}
              className="absolute inset-0 flex flex-col gap-4 bg-[radial-gradient(ellipse_at_50%_20%,#17110f_0%,#070607_70%,#030303_100%)] p-6">
              <div className="flex flex-wrap items-center gap-4 text-[14px] font-bold uppercase tracking-[0.25em] text-[#d8d0bc]">
                <span>{st.name} · <span className="text-[#9be8b4]">{busy === "lock" ? "locking…" : "unlocked"}</span></span>
                <span className="min-w-0 flex-1 truncate text-[12px] font-medium normal-case tracking-normal text-[#ff8a94]">{msg}</span>
                <button className={link} onClick={allVaults}>All vaults</button>
                {st.kind === "cryfs" && <button className={link} onClick={() => void openFolder()}>Open in file manager</button>}
                <button className={link} disabled={busy === "lock"} onClick={lock}>{st.kind === "nova" ? "Lock" : "Lock & unmount"}</button>
                <button className={link} onClick={close}>Close · Esc</button>
              </div>
              <div className="min-h-0 flex-1"><VaultBrowser vault={st} /></div>
            </motion.div>
          ) : (
            <VaultStage phase={mounted && !files ? "open" : door} initialOpen={returning} input={ready && !mounted} placeholder="Vault password"
              busy={busy !== ""} error={problem} onSubmit={(v) => void unlock(v)} onOpened={() => setFiles(true)}
              heading={<>{st?.name ?? "Private vault"} · <span className={mounted ? "text-[#9be8b4]" : "text-[#f6f0e0]"}>{stateWord}</span></>}
              hint={working ? msg : mounted ? "Your vault is unlocked" : "Enter your vault password"}>
              {st && st.kind === "cryfs" && !st.installed && <div className="pointer-events-auto w-[min(520px,90vw)] rounded-xl bg-black/55 p-4 text-left"><MissingTool id="cryfs" compact onFixed={refresh} /></div>}
              <div className="flex items-center gap-5 text-[#b8b19c]">
                <button className={link} onClick={allVaults} disabled={busy !== ""}>All vaults</button>
                {mounted && <button className={link} disabled={busy === "lock"} onClick={lock}>{busy === "lock" ? "Locking…" : "Lock"}</button>}
                <button className={link} onClick={close}>Close · Esc</button>
              </div>
            </VaultStage>
          )}
        </motion.div>
      )}
    </AnimatePresence>
  );
}
