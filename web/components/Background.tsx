"use client";
import { Component, Suspense, createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import { api } from "@/lib/bridge";
import { Scene } from "./Scene";
import { ANIMATED } from "./threeui/bg/registry";

export type BgItem = { id: string; name: string; thumb: string; current: boolean };
type Prefs = { dim: number; blur: number };
type Ctx = {
  items: BgItem[]; dataUrl: string; animated: string; prefs: Prefs;
  upload: (file: File) => Promise<void>; select: (id: string | null) => Promise<void>; remove: (id: string) => Promise<void>; setPrefs: (p: Partial<Prefs>) => void;
};
const BgCtx = createContext<Ctx | null>(null);
export const useBackground = () => useContext(BgCtx)!;

/** Pictures are shrunk in the window before upload: a 4000px photo becomes a ~1 MB JPEG, plus a small preview. */
async function shrink(file: File, maxSide: number, quality: number): Promise<string> {
  const bmp = await createImageBitmap(file);
  const k = Math.min(1, maxSide / Math.max(bmp.width, bmp.height));
  const c = document.createElement("canvas");
  c.width = Math.max(1, Math.round(bmp.width * k)); c.height = Math.max(1, Math.round(bmp.height * k));
  c.getContext("2d")!.drawImage(bmp, 0, 0, c.width, c.height);
  bmp.close();
  return c.toDataURL("image/jpeg", quality).split(",")[1];
}

export function BackgroundProvider({ children }: { children: ReactNode }) {
  const [items, setItems] = useState<BgItem[]>([]);
  const [dataUrl, setDataUrl] = useState("");
  const [animated, setAnimated] = useState("");
  const [prefs, setPrefsState] = useState<Prefs>({ dim: 45, blur: 0 });
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);

  const reload = useCallback(async () => {
    const [list, cur] = await Promise.all([api<BgItem[]>("bg.list"), api<{ dataUrl: string; animated: string } & Prefs>("bg.current")]);
    setItems(list); setDataUrl(cur.dataUrl); setAnimated(cur.animated ?? ""); setPrefsState({ dim: cur.dim, blur: cur.blur });
  }, []);
  useEffect(() => { reload().catch(() => {}); }, [reload]);

  const upload = useCallback(async (file: File) => {
    if (!/^image\/(png|jpe?g|webp|gif|bmp|avif)$/.test(file.type)) throw new Error("Please choose a picture file (PNG, JPEG, WebP…).");
    let data = await shrink(file, 2560, 0.86);
    if (data.length > 7_000_000) data = await shrink(file, 1920, 0.7);
    const thumb = await shrink(file, 360, 0.7);
    await api("bg.add", { name: file.name.replace(/\.[^.]+$/, ""), data, thumb });
    await reload();
  }, [reload]);
  const select = useCallback(async (id: string | null) => { await api("bg.select", { id }); await reload(); }, [reload]);
  const remove = useCallback(async (id: string) => { await api("bg.delete", { id }); await reload(); }, [reload]);
  const setPrefs = useCallback((p: Partial<Prefs>) => {
    setPrefsState((cur) => {
      const next = { ...cur, ...p };
      if (timer.current) clearTimeout(timer.current);
      timer.current = setTimeout(() => { api("bg.prefs", next).catch(() => {}); }, 300);
      return next;
    });
  }, []);

  return <BgCtx.Provider value={{ items, dataUrl, animated, prefs, upload, select, remove, setPrefs }}>{children}</BgCtx.Provider>;
}

class Guard extends Component<{ children: ReactNode }, { failed: boolean }> {
  state = { failed: false };
  static getDerivedStateFromError() { return { failed: true }; }
  render() { return this.state.failed ? <Scene /> : this.props.children; }   // a background that can't start never breaks the app
}

/** The page sits above the animation, so pointer movement is passed down to it (the effects react to the cursor). */
function usePointerForward(host: React.RefObject<HTMLDivElement | null>) {
  useEffect(() => {
    const send = (e: PointerEvent) => {
      const el = host.current?.querySelector(".threeui-background");
      if (el) el.dispatchEvent(new PointerEvent(e.type, { clientX: e.clientX, clientY: e.clientY, pointerId: e.pointerId, bubbles: false }));
    };
    window.addEventListener("pointermove", send, { passive: true });
    return () => window.removeEventListener("pointermove", send);
  }, [host]);
}

function AnimatedLayer({ id }: { id: string }) {
  const host = useRef<HTMLDivElement>(null);
  const { prefs } = useBackground();
  usePointerForward(host);
  const item = ANIMATED.find((a) => a.id === id);
  if (!item) return <Scene />;
  const Bg = item.Component;
  return (
    <div ref={host} className="pointer-events-none fixed inset-0 z-0 overflow-hidden bg-black" aria-hidden>
      <div className="absolute inset-0" style={{ filter: prefs.blur ? `blur(${prefs.blur}px)` : undefined }}>
        <Guard><Suspense fallback={null}><Bg /></Suspense></Guard>
      </div>
      <div className="absolute inset-0 bg-black" style={{ opacity: prefs.dim / 100 }} />
    </div>
  );
}

/** What is behind everything: an animated ThreeUI scene, your picture (cover-fit, dimmed/blurred), or the 3D nebula. */
export function BackgroundLayer() {
  const { dataUrl, animated, prefs } = useBackground();
  if (animated) return <AnimatedLayer id={animated} />;
  if (!dataUrl) return <Scene />;
  return (
    <div className="pointer-events-none fixed inset-0 z-0 overflow-hidden bg-black" aria-hidden>
      <div className="absolute -inset-6 bg-cover bg-center" style={{ backgroundImage: `url(${dataUrl})`, filter: `blur(${prefs.blur}px)`, transform: "scale(1.03)" }} />
      <div className="absolute inset-0 bg-black" style={{ opacity: prefs.dim / 100 }} />
      <div className="absolute inset-0 bg-[radial-gradient(120%_90%_at_50%_100%,rgba(0,0,0,0.55),transparent_60%)]" />
    </div>
  );
}
