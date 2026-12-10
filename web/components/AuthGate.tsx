"use client";
import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";
import { api } from "@/lib/bridge";
import { Button } from "./Button";
import { ElementalBackdrop } from "./ElementalBackdrop";
import { GlassScene, PANE } from "./GlassScene";
import { GommageLogin } from "./GommageLogin";
import { inputCls } from "./ui";
import { IS_WEB } from "./web/webMode";

export type Profile = { name: string; needsSetup: boolean; lockEnabled: boolean; locked: boolean };
export type ProfileEntry = { name: string; lock: boolean };
type Ctx = {
  profile: Profile | null; refresh: () => Promise<void>; lockNow: () => Promise<void>; update: (p: { name?: string; lock?: boolean }) => Promise<void>;
  profiles: ProfileEntry[]; addProfile: () => void; switchTo: (name: string) => Promise<void>; removeProfile: (name: string) => Promise<void>;
};

const ProfileCtx = createContext<Ctx>({ profile: null, refresh: async () => {}, lockNow: async () => {}, update: async () => {}, profiles: [], addProfile: () => {}, switchTo: async () => {}, removeProfile: async () => {} });
export const useProfile = () => useContext(ProfileCtx);

const greet = () => { const h = new Date().getHours(); return h < 5 ? "Working late" : h < 12 ? "Good morning" : h < 18 ? "Good afternoon" : "Good evening"; };

/** `showMark`: the water draws the app icon as a dot matrix, and the card sits beside it so the icon stays visible.
 *  The card is a pane of the vendored liquid-glass scene (GlassScene.tsx). */
export function Card({ children, showMark = false, wide = false }: { children: ReactNode; showMark?: boolean; wide?: boolean }) {
  return (
    <GlassScene tone="water" dim={0.1}>
      <ElementalBackdrop dots={showMark} className={`absolute inset-0 z-0 ${showMark ? "[-webkit-mask-image:linear-gradient(to_right,#000_38%,transparent_60%)] [mask-image:linear-gradient(to_right,#000_38%,transparent_60%)]" : ""}`} />
      <div className={`pointer-events-none relative z-10 grid h-screen justify-items-center overflow-y-auto p-6 ${showMark ? "items-center md:justify-items-end md:pr-[7vw]" : "place-items-center"}`}>
        <div {...PANE} className={`pointer-events-auto max-w-full rounded-[32px] p-8 ${wide ? "max-h-[92vh] w-[640px] overflow-y-auto" : "w-[440px]"}`}>
          <div className="mb-6 flex items-center gap-3"><img src="/nova-icon.png" alt="" className="h-12 w-12" /><span className="text-[22px] font-bold tracking-[0.3em]">NOVA</span></div>
          {children}
        </div>
      </div>
    </GlassScene>
  );
}

function Welcome({ onDone, adding = false, onCancel }: { onDone: () => void; adding?: boolean; onCancel?: () => void }) {
  const [name, setName] = useState("");
  const [lock, setLock] = useState(true);
  const [err, setErr] = useState("");
  const go = async () => {
    try { await api(adding ? "profile.add" : "profile.setup", { name, lock }); onDone(); } catch (e) { setErr((e as Error).message); }
  };
  return (
    <Card showMark>
      <h1 className="text-[26px] font-bold leading-tight">{adding ? "Add a profile. Who is it for?" : IS_WEB ? "Welcome to NOVA. Create your demo profile." : "Welcome. What should I call you?"}</h1>
      <p className="mt-2 text-muted">{adding ? "Profiles share this computer's notes, projects and workflows. Each one has its own name and its own lock choice." : "NOVA keeps everything on this computer. Your name is used for greetings and in your meeting notes."}</p>
      <input autoFocus className={`${inputCls} mt-5`} value={name} placeholder="Your name" maxLength={60}
        onChange={(e) => { setName(e.target.value); setErr(""); }} onKeyDown={(e) => e.key === "Enter" && go()} />
      {!IS_WEB && <label className="mt-4 flex cursor-pointer items-start gap-3">
        <input type="checkbox" className="mt-1" checked={lock} onChange={(e) => setLock(e.target.checked)} />
        <span><span className="block">Lock NOVA with my admin password</span>
          <span className="block text-[12px] text-muted">When NOVA starts, it asks for your administrator password on the lock screen before anything opens. The password is checked by the system (sudo) and never saved, and NOVA still runs as you, not as root. You can change this in Settings.</span></span>
      </label>}
      {err && <p className="mt-3 text-[13px] text-danger">{err}</p>}
      <Button kind="primary" className="mt-5 w-full" disabled={!name.trim()} onClick={go}>{adding ? "Add profile" : "Continue"}</Button>
      {onCancel && <Button className="mt-2 w-full" onClick={onCancel}>Cancel</Button>}
    </Card>
  );
}

function Lock({ name, onDone }: { name: string; onDone: () => void }) {
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [burst, setBurst] = useState(false);
  const [names, setNames] = useState<string[]>([]);
  const [target, setTarget] = useState(name);          // the profile being logged in to
  useEffect(() => { api<{ profiles: ProfileEntry[] }>("profiles.list").then((r) => setNames(r.profiles.map((p) => p.name))).catch(() => {}); }, []);
  const unlock = useCallback(async (password: string) => {
    if (!password) { setErr("Enter your admin password."); return; }
    setBusy(true); setErr("");
    try { await api("auth.unlock", { password, name: target }); setBurst(true); setTimeout(onDone, 1500); } catch (e) { setErr((e as Error).message); setBusy(false); }
  }, [onDone, target]);
  return (
    <GommageLogin glass heading={<>{greet()}, <span className="text-white">{target}</span></>} busy={busy} error={err} onSubmit={unlock} burst={burst}
      hint="Enter your admin password · press login">
      {names.length > 1 && (
        <div role="radiogroup" aria-label="Profile" className="relative z-10 mt-4 flex max-w-[460px] flex-wrap justify-center gap-2">
          {names.map((n) => (
            <button key={n} {...PANE} role="radio" aria-checked={n === target} disabled={busy} onClick={() => { setTarget(n); setErr(""); }}
              className={`cursor-pointer rounded-full px-4 py-1.5 text-[13px] font-semibold tracking-[0.12em] disabled:opacity-50 ${n === target ? "text-white underline decoration-white/70 underline-offset-4" : "text-[#b4b4c8] hover:text-white"}`}>{n}</button>
          ))}
        </div>
      )}
    </GommageLogin>
  );
}

/** Nothing else in NOVA is drawn (or can call the engine) until the person is set up and unlocked. */
export function AuthGate({ children }: { children: ReactNode }) {
  const [profile, setProfile] = useState<Profile | null>(null);
  const [failed, setFailed] = useState(false);
  const [adding, setAdding] = useState(false);
  const [profiles, setProfiles] = useState<ProfileEntry[]>([]);
  const refresh = useCallback(async () => {
    try {
      const p = await api<Profile>("profile.get");
      setProfile(p); setFailed(false); setAdding(false);
      if (!p.needsSetup && !p.locked) api<{ profiles: ProfileEntry[] }>("profiles.list").then((r) => setProfiles(r.profiles)).catch(() => {});
    } catch { setFailed(true); }
  }, []);
  useEffect(() => { void refresh(); }, [refresh]);
  const lockNow = useCallback(async () => { setProfile(await api<Profile>("auth.lock")); }, []);
  const update = useCallback(async (p: { name?: string; lock?: boolean }) => { setProfile(await api<Profile>("profile.update", p)); }, []);

  if (!profile) return failed ? <Card><p className="text-muted">NOVA’s engine isn’t answering. Quit it from the tray and start it again.</p></Card> : null;
  const switchTo = async (name: string) => { await api("profile.switch", { name }); await refresh(); };
  const removeProfile = async (name: string) => { const r = await api<{ profiles: ProfileEntry[] }>("profile.remove", { name }); setProfiles(r.profiles); };

  if (profile.needsSetup) return <Welcome onDone={refresh} />;
  if (profile.locked) return <Lock name={profile.name} onDone={refresh} />;
  if (adding) return <Welcome adding onDone={refresh} onCancel={() => setAdding(false)} />;
  return <ProfileCtx.Provider value={{ profile, refresh, lockNow, update, profiles, addProfile: () => setAdding(true), switchTo, removeProfile }}>{children}</ProfileCtx.Provider>;
}
