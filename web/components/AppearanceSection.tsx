"use client";
import { Range } from "./Range";
import { useEffect, useRef, useState } from "react";
import { useToast, useNotify } from "@/lib/toast";
import { useBackground } from "./Background";
import { ANIMATED } from "./threeui/bg/registry";
import { Button } from "./Button";

export function AppearanceSection() {
  const bg = useBackground();
  const toast = useToast(), notify = useNotify();
  const input = useRef<HTMLInputElement>(null);
  const box = useRef<HTMLElement>(null);
  const [busy, setBusy] = useState(false);
  const [over, setOver] = useState(false);

  useEffect(() => {
    if (new URLSearchParams(location.search).get("section") === "appearance") box.current?.scrollIntoView({ block: "start" });
  }, []);

  const add = async (files: FileList | File[]) => {
    setBusy(true);
    try {
      for (const f of Array.from(files)) await bg.upload(f);
      notify("Background added");
    } catch (e) { toast(e); } finally { setBusy(false); if (input.current) input.current.value = ""; }
  };
  const act = (p: Promise<unknown>) => p.catch(toast);
  const none = !bg.items.some((i) => i.current) && !bg.animated;

  return (
    <section ref={box} id="appearance" className="glass grid gap-4 rounded-card p-5 lg:col-span-2"
      onDragOver={(e) => { e.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)}
      onDrop={(e) => { e.preventDefault(); setOver(false); if (e.dataTransfer.files.length) void add(e.dataTransfer.files); }}>
      <div className="flex items-center gap-3">
        <h2 className="flex-1 text-[16px] font-semibold">Appearance</h2>
        <input ref={input} type="file" accept="image/*" multiple hidden aria-label="Choose background pictures" onChange={(e) => e.target.files && add(e.target.files)} />
        <Button kind="primary" disabled={busy} onClick={() => input.current?.click()}>{busy ? "Adding…" : "Add picture"}</Button>
      </div>
      <p className="text-[12px] text-muted">Pick any picture as NOVA’s background, or drop files here. Pictures are shrunk and kept only on this computer.</p>
      <div className={`grid grid-cols-3 gap-3 rounded-xl p-1 lg:grid-cols-5 transition-colors ${over ? "bg-accent/15 ring-1 ring-accent" : ""}`}>
        <button onClick={() => act(bg.select(null))} aria-pressed={none}
          className={`grid aspect-video cursor-pointer place-items-center rounded-xl border text-[12px] transition-colors ${none ? "border-accent bg-accent/15" : "border-white/10 bg-white/[0.04] hover:bg-white/[0.09]"}`}>
          Animated nebula<br /><span className="text-muted">(default)</span></button>
        {bg.items.map((i) => (
          <div key={i.id} className="group relative aspect-video overflow-hidden rounded-xl">
            <button onClick={() => act(bg.select(i.id))} aria-pressed={i.current} title={i.name}
              className={`absolute inset-0 cursor-pointer rounded-xl border-2 bg-cover bg-center transition-[border-color,transform] ${i.current ? "border-accent" : "border-transparent hover:scale-[1.03]"}`}
              style={{ backgroundImage: `url(${i.thumb})` }}><span className="sr-only">{i.name}</span></button>
            <button onClick={() => act(bg.remove(i.id))} aria-label={`Delete ${i.name}`}
              className="absolute right-1.5 top-1.5 grid h-6 w-6 cursor-pointer place-items-center rounded-full bg-black/65 text-[11px] text-white opacity-0 transition-opacity group-hover:opacity-100 focus-visible:opacity-100">✕</button>
          </div>
        ))}
      </div>
      <div>
        <h3 className="mb-2 text-[13px] font-medium text-muted">Animated backgrounds</h3>
        <div className="grid grid-cols-3 gap-3 lg:grid-cols-5">
          {ANIMATED.map((a) => (
            <button key={a.id} onClick={() => act(bg.select(`anim:${a.id}`))} aria-pressed={bg.animated === a.id}
              className={`relative aspect-video cursor-pointer overflow-hidden rounded-xl border-2 text-left transition-[border-color,transform] ${bg.animated === a.id ? "border-accent" : "border-transparent hover:scale-[1.03]"}`}
              style={{ background: a.swatch }}>
              <span className="absolute inset-x-0 bottom-0 bg-black/55 px-2 py-1 text-[12px]">{a.name}</span>
            </button>
          ))}
        </div>
        <p className="mt-2 text-[11px] text-muted/80">Animations by ThreeUI Community (MIT licence). They run on your graphics card; pick a picture or the default if your laptop gets warm.</p>
      </div>
      {!none && (
        <div className="grid gap-3">
          {([["dim", "Darken", 0, 90], ["blur", "Blur", 0, 24]] as const).map(([k, label, min, max]) => (
            <label key={k} className="flex items-center gap-3 text-[13px]">
              <span className="w-16 text-muted">{label}</span>
              <Range min={min} max={max} value={bg.prefs[k]} onChange={(e) => bg.setPrefs({ [k]: +e.target.value })} className="flex-1" />
              <span className="w-8 text-right text-muted [font-variant-numeric:tabular-nums]">{bg.prefs[k]}</span>
            </label>
          ))}
        </div>
      )}
    </section>
  );
}
