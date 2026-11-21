"use client";
import { useEffect, useState } from "react";
import { Button } from "@/components/Button";
import { useProfile } from "@/components/AuthGate";
import { AppearanceSection } from "@/components/AppearanceSection";
import { Empty, Label, Page, inputCls } from "@/components/ui";
import { api } from "@/lib/bridge";
import { useNotify, useToast } from "@/lib/toast";
import type { AppSettings } from "@/lib/types";
import { MissingTool } from "@/components/MissingTool";
import { VaultSettings } from "@/components/VaultSettings";
import { MusicFolders } from "@/components/music/MusicFolders";
import { BluetoothControl } from "@/components/music/BluetoothControl";
import { AnswerSettings } from "@/components/AnswerSettings";
import { MicrophoneSetting } from "@/components/MicrophoneSetting";
import { RecordingsFolder } from "@/components/RecordingsFolder";

export default function SettingsPage() {
  const toast = useToast(), notify = useNotify();
  const [s, setS] = useState<AppSettings | null>(null);
  const { profile, update, lockNow } = useProfile();
  const [name, setName] = useState(profile?.name ?? "");

  useEffect(() => { api<AppSettings>("settings.getAll").then(setS).catch(toast); }, [toast]);

  const set = async (key: keyof AppSettings, value: string | boolean) => {
    try { setS(await api<AppSettings>("settings.set", { key, value })); notify("Saved"); } catch (e) { toast(e); }
  };

  if (!s) return <Page title="Settings"><Empty>Loading…</Empty></Page>;
  return (
    <Page title="Settings">
      <div className="grid max-w-5xl items-start gap-4 lg:grid-cols-2">
        <AppearanceSection />
        <section className="glass grid gap-4 rounded-card p-5">
          <h2 className="text-[16px] font-semibold">You</h2>
          <Label text="Your name">
            <div className="flex gap-2">
              <input className={inputCls} value={name} maxLength={60} onChange={(e) => setName(e.target.value)} />
              <Button onClick={() => update({ name }).then(() => notify("Saved")).catch(toast)}>Save</Button>
            </div>
          </Label>
          <label className="flex cursor-pointer items-start gap-3">
            <input type="checkbox" className="mt-1" checked={!!profile?.lockEnabled} onChange={(e) => update({ lock: e.target.checked }).then(() => notify("Saved")).catch(toast)} />
            <span><span className="block">Ask for my admin password when NOVA starts</span>
              <span className="block text-[12px] text-muted">Asked on NOVA’s own lock screen and checked by the system (sudo); NOVA never stores the password and still runs as you, not as root.</span></span>
          </label>
          {profile?.lockEnabled && <div><Button onClick={() => lockNow().catch(toast)}>🔒 Lock now</Button></div>}
        </section>
        <section className="glass grid gap-4 rounded-card p-5">
          <h2 className="text-[16px] font-semibold">Tools</h2>
          {(["editor_cmd", "terminal_cmd"] as const).map((k) => (
            <Label key={k} text={k === "editor_cmd" ? "Editor command (default: code)" : "Terminal command (default: konsole)"}>
              <div className="flex gap-2">
                <input className={inputCls} value={s[k]} onChange={(e) => setS({ ...s, [k]: e.target.value })} />
                <Button onClick={() => set(k, s[k])}>Save</Button>
              </div>
            </Label>
          ))}
        </section>
        <section className="glass rounded-card p-5">
          <h2 className="text-[16px] font-semibold">Privacy in meetings</h2>
          <label className="mt-3 flex cursor-pointer items-center gap-3">
            <input type="checkbox" checked={s.stealth} onChange={(e) => set("stealth", e.target.checked)} />
            <span>Hide NOVA from screen sharing and recordings</span>
          </label>
          <p className="mt-2 text-[12px] text-muted">KDE only. Marks NOVA’s windows “excluded from capture” and keeps the floating pill on top. Works for portal-based sharing (browsers, Zoom, Teams, OBS). If it ever fails, right-click a window’s title bar → More Actions → Exclude from Capture.</p>
        </section>
        <MicrophoneSetting />
        <AnswerSettings />
        <RecordingsFolder settings={s} onChange={setS} />
        <VaultSettings />
        <MusicFolders />
        <BluetoothControl />

        <section className="glass grid gap-4 rounded-card p-5 lg:col-span-2">
          <h2 className="text-[16px] font-semibold">Required programs</h2>
          <p className="text-[12px] text-muted">NOVA uses these programs on your computer. If one is missing, install it here or point NOVA to where it lives.</p>
          <div className="grid gap-4 lg:grid-cols-2">
            {["docker", "cryfs", "ffmpeg", "pactl", "xdg-open", "screen-capture"].map((d) => (
              <div key={d} className="rounded-xl border border-white/10 p-3"><h3 className="text-[14px] font-medium">{d.replace("-", " ")}</h3><MissingTool id={d} compact /></div>
            ))}
          </div>
        </section>
        <section className="glass rounded-card p-5">
          <h2 className="text-[16px] font-semibold">Startup</h2>
          <label className="mt-3 flex cursor-pointer items-center gap-3">
            <input type="checkbox" checked={s.start_in_tray} onChange={(e) => set("start_in_tray", e.target.checked)} />
            <span>Start in tray on login</span>
          </label>
          <p className="mt-2 text-[12px] text-muted">Adds or removes ~/.config/autostart/nova.desktop. Closing the window hides NOVA to the tray; use the tray menu to quit.</p>
        </section>
        <section className="glass rounded-card p-5">
          <h2 className="text-[16px] font-semibold">Quick note from any app</h2>
          <p className="mt-2 text-[13px] text-muted">
            KDE System Settings → Keyboard → Shortcuts → Add Command, then bind a key (for example Meta+Shift+N) to:
          </p>
          <code className="mt-2 block select-all break-all rounded-btn bg-black/30 p-2 text-[12px]">{`"${s.launcher}" --quick-note`}</code>
          <p className="mt-2 text-[12px] text-muted">A small floating pill opens: type, press Enter, done. During a meeting the note is timestamped; otherwise it becomes a note in Notes.</p>
        </section>
      </div>
    </Page>
  );
}
