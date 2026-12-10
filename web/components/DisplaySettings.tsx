"use client";
import { api } from "@/lib/bridge";
import { useNotify, useToast } from "@/lib/toast";
import type { AppSettings } from "@/lib/types";
import { applyTheme } from "./ThemeSync";
import { Label, inputCls } from "./ui";

/** Colours (follow the desktop or NOVA's own) and how much the animated parts may use the GPU. */
export function DisplaySettings({ settings, onChange }: { settings: AppSettings; onChange: (s: AppSettings) => void }) {
  const toast = useToast(), notify = useNotify();
  const save = (key: "theme_source" | "performance", value: string) =>
    api<AppSettings>("settings.set", { key, value }).then(async (s) => { onChange(s); if (key === "theme_source") await applyTheme(s.theme_source); notify(key === "performance" ? "Saved. Applies the next time NOVA starts" : "Saved"); }).catch(toast);
  return (
    <section className="glass grid gap-3 rounded-card p-5">
      <h2 className="text-[16px] font-semibold">Colours and performance</h2>
      <Label text="Colours">
        <select className={inputCls} value={settings.theme_source} onChange={(e) => void save("theme_source", e.target.value)}>
          <option value="system">Follow my desktop theme</option>
          <option value="nova">NOVA’s own colours</option>
        </select>
      </Label>
      <p className="text-[12.5px] text-muted">Uses your KDE colour scheme and accent colour. A light scheme only changes the accent, because NOVA is designed on dark surfaces.</p>
      <Label text="Background animation">
        <select className={inputCls} value={settings.performance} onChange={(e) => void save("performance", e.target.value)}>
          <option value="efficient">Efficient: still background, animations only while NOVA is in use</option>
          <option value="full">Full: animated 3D background</option>
        </select>
      </Label>
      <p className="text-[12.5px] text-muted">Animations always stop while NOVA is hidden or you are working in another window, and run at 30 frames a second.</p>
    </section>
  );
}
