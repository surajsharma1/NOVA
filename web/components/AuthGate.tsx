"use client";
import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";
import { api } from "@/lib/bridge";
import { Button } from "./Button";
import { ElementalBackdrop } from "./ElementalBackdrop";
import { GommageLogin } from "./GommageLogin";
import { inputCls } from "./ui";

export type Profile = { name: string; needsSetup: boolean; lockEnabled: boolean; locked: boolean };
type Ctx = { profile: Profile | null; refresh: () => Promise<void>; lockNow: () => Promise<void>; update: (p: { name?: string; lock?: boolean }) => Promise<void> };

const ProfileCtx = createContext<Ctx>({ profile: null, refresh: async () => {}, lockNow: async () => {}, update: async () => {} });
export const useProfile = () => useContext(ProfileCtx);

const greet = () => { const h = new Date().getHours(); return h < 5 ? "Working late" : h < 12 ? "Good morning" : h < 18 ? "Good afternoon" : "Good evening"; };

function Card({ children }: { children: ReactNode }) {
  return (
    <>
      <ElementalBackdrop />
      <div className="pointer-events-none relative z-10 grid h-screen place-items-center p-6">
        <div className="glass pointer-events-auto w-[440px] max-w-full rounded-card bg-black/45 p-8">
          <div className="mb-6 flex items-center gap-3"><img src="/nova-icon.png" alt="" className="h-12 w-12" /><span className="text-[22px] font-bold tracking-[0.3em]">NOVA</span></div>
          {children}
        </div>
      </div>
    </>
  );
}

function Welcome({ onDone }: { onDone: () => void }) {
  const [name, setName] = useState("");
  const [lock, setLock] = useState(true);
  const [err, setErr] = useState("");
  const go = async () => {
    try { await api("profile.setup", { name, lock }); onDone(); } catch (e) { setErr((e as Error).message); }
  };
  return (
    <Card>
      <h1 className="text-[26px] font-bold leading-tight">Welcome. What should I call you?</h1>
      <p className="mt-2 text-muted">NOVA keeps everything on this computer. Your name is used for greetings and in your meeting notes.</p>
      <input autoFocus className={`${inputCls} mt-5`} value={name} placeholder="Your name" maxLength={60}
        onChange={(e) => { setName(e.target.value); setErr(""); }} onKeyDown={(e) => e.key === "Enter" && go()} />
      <label className="mt-4 flex cursor-pointer items-start gap-3">
        <input type="checkbox" className="mt-1" checked={lock} onChange={(e) => setLock(e.target.checked)} />
        <span><span className="block">Lock NOVA with my admin password</span>
          <span className="block text-[12px] text-muted">When NOVA starts, it asks for your administrator password on the lock screen before anything opens. The password is checked by the system (sudo) and never saved, and NOVA still runs as you, not as root. You can change this in Settings.</span></span>
      </label>
      {err && <p className="mt-3 text-[13px] text-danger">{err}</p>}
      <Button kind="primary" className="mt-5 w-full" disabled={!name.trim()} onClick={go}>Continue</Button>
    </Card>
  );
}

function Lock({ name, onDone }: { name: string; onDone: () => void }) {
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [burst, setBurst] = useState(false);
  const unlock = useCallback(async (password: string) => {
    if (!password) { setErr("Enter your admin password."); return; }
    setBusy(true); setErr("");
    try { await api("auth.unlock", { password }); setBurst(true); setTimeout(onDone, 1500); } catch (e) { setErr((e as Error).message); setBusy(false); }
  }, [onDone]);
  return <GommageLogin heading={<>{greet()}, <span className="text-[#e9e2d0]">{name}</span></>} busy={busy} error={err} onSubmit={unlock} burst={burst}
    hint="Enter your admin password · press login" />;
}

/** Nothing else in NOVA is drawn (or can call the engine) until the person is set up and unlocked. */
export function AuthGate({ children }: { children: ReactNode }) {
  const [profile, setProfile] = useState<Profile | null>(null);
  const [failed, setFailed] = useState(false);
  const refresh = useCallback(async () => {
    try { setProfile(await api<Profile>("profile.get")); setFailed(false); } catch { setFailed(true); }
  }, []);
  useEffect(() => { void refresh(); }, [refresh]);
  const lockNow = useCallback(async () => { setProfile(await api<Profile>("auth.lock")); }, []);
  const update = useCallback(async (p: { name?: string; lock?: boolean }) => { setProfile(await api<Profile>("profile.update", p)); }, []);

  if (!profile) return failed ? <Card><p className="text-muted">NOVA’s engine isn’t answering. Quit it from the tray and start it again.</p></Card> : null;
  if (profile.needsSetup) return <Welcome onDone={refresh} />;
  if (profile.locked) return <Lock name={profile.name} onDone={refresh} />;
  return <ProfileCtx.Provider value={{ profile, refresh, lockNow, update }}>{children}</ProfileCtx.Provider>;
}
