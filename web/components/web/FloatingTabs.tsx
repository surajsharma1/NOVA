"use client";
import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import { api } from "@/lib/bridge";
import { IS_WEB } from "./webMode";
import { WebGuide } from "./WebGuide";

/* The web demo's version of NOVA's two floating desktop tabs: the always-on-top assistant window and the meeting-recorder pill, plus
   "another space": a pretend Linux desktop that shows them floating over other apps. All glass panes use the app-wide `glass` class. */
type Key = "assistant" | "recorder" | "space" | "guide";
type Float = { assistant: boolean; recorder: boolean; space: boolean; guide: boolean; toggle: (k: Key) => void };
const Ctx = createContext<Float>({ assistant: false, recorder: false, space: false, guide: false, toggle: () => {} });
export const useFloat = () => useContext(Ctx);

export function FloatProvider({ children }: { children: ReactNode }) {
  const [s, setS] = useState({ assistant: false, recorder: false, space: false, guide: false });
  const toggle = useCallback((k: Key) => setS((cur) => {
    if (k === "space") { const on = !cur.space; return { ...cur, space: on, assistant: on, recorder: on }; }   // the desktop view shows both tabs
    return { ...cur, [k]: !cur[k] };
  }), []);
  return (
    <Ctx.Provider value={{ ...s, toggle }}>
      {children}
      {IS_WEB && <FloatLayer />}
    </Ctx.Provider>
  );
}

function FloatLayer() {
  const { assistant, recorder, space, guide, toggle } = useFloat();
  return (
    <>
      {guide && <WebGuide onClose={() => toggle("guide")} />}
      {space && <Space onBack={() => toggle("space")} />}
      {assistant && <NovaOverlay onClose={() => toggle("assistant")} />}
      {recorder && <Recorder x={space ? 520 : 400} onClose={() => toggle("recorder")} />}
    </>
  );
}

/** A glass window that floats above everything and can be dragged by its title bar. */
function FloatWindow({ title, x, y, w, onClose, children }: { title: string; x: number; y: number; w: number; onClose: () => void; children: ReactNode }) {
  const [pos, setPos] = useState({ x, y });
  const drag = useRef<{ dx: number; dy: number } | null>(null);
  const down = (e: React.PointerEvent) => { drag.current = { dx: e.clientX - pos.x, dy: e.clientY - pos.y }; (e.target as HTMLElement).setPointerCapture(e.pointerId); };
  const move = (e: React.PointerEvent) => { const d = drag.current; if (d) setPos({ x: Math.max(0, Math.min(innerWidth - 80, e.clientX - d.dx)), y: Math.max(0, Math.min(innerHeight - 60, e.clientY - d.dy)) }); };
  return (
    <section className="glass fixed z-[70] overflow-hidden rounded-[22px] shadow-[0_24px_60px_rgba(0,0,0,.55)]" style={{ left: pos.x, top: pos.y, width: Math.min(w, innerWidth - 16) }} aria-label={title}>
      <header onPointerDown={down} onPointerMove={move} onPointerUp={() => { drag.current = null; }} className="flex cursor-grab touch-none items-center gap-2 border-b border-white/10 px-4 py-2.5 active:cursor-grabbing">
        <span className="h-2 w-2 rounded-full bg-accent shadow-[0_0_8px_#7c5cff]" />
        <h2 className="flex-1 text-[13px] font-semibold tracking-wide">{title}</h2>
        <button aria-label={`Close ${title}`} onClick={onClose} className="grid h-6 w-6 cursor-pointer place-items-center rounded-full text-white/70 hover:bg-white/15">✕</button>
      </header>
      {children}
    </section>
  );
}

const OVERLAY_W = 460;
type NovaPage = { set: (s: string, label?: string) => void; turn: (role: string, text: string) => void };
type Frame = { x: number; y: number; w: number; h: number };

/** The floating assistant: the very page the desktop "Hey Nova" window shows (animated orb, one conversation box), in a frame.
    The page reports what the person did (typed, closed, resized, dragged) by message; this talks to the demo's assistant and answers. */
function NovaOverlay({ onClose }: { onClose: () => void }) {
  const ref = useRef<HTMLIFrameElement>(null);
  const [f, setF] = useState<Frame>(() => ({ x: Math.max(8, innerWidth - OVERLAY_W - 24), y: 70, w: OVERLAY_W, h: 96 }));
  const page = () => (ref.current?.contentWindow as (Window & { nova?: NovaPage }) | null)?.nova;
  const busy = useRef(false);
  const ask = useCallback(async (text: string) => {
    const n = page();
    if (!n || busy.current) return;
    busy.current = true;
    n.set("listening"); n.turn("you", text); n.set("thinking");
    try {
      const { jobId } = await api<{ jobId: number }>("assistant.send", { text });
      let say = "";
      for (let i = 0; i < 80; i++) {
        await new Promise((r) => setTimeout(r, 400));
        const r = await api<{ status: string; say?: string }>("assistant.poll", { jobId });
        if (r.status !== "running") { say = r.say || "Done."; break; }
      }
      if (!say) throw new Error("That took too long. Try again.");
      n.set("speaking"); n.turn("nova", say);
      setTimeout(() => n.set("listening"), 2500);
    } catch (e) { n.set("error"); n.turn("err", (e as Error).message); }
    busy.current = false;
  }, []);
  useEffect(() => {
    const on = (e: MessageEvent) => {
      if (e.source !== ref.current?.contentWindow) return;
      const m = (e.data as { nova?: { name: string; [k: string]: unknown } } | null)?.nova;
      if (!m) return;
      if (m.name === "close") onClose();
      else if (m.name === "typed") void ask(String(m.text));
      else if (m.name === "size") setF((c) => ({ ...c, h: Number(m.h) || c.h, w: Math.min(Number(m.w) || c.w, innerWidth - 16) }));
      else if (m.name === "move") setF((c) => ({ ...c, x: Math.max(0, Math.min(innerWidth - 120, c.x + Number(m.dx))), y: Math.max(0, Math.min(innerHeight - 60, c.y + Number(m.dy))) }));
    };
    addEventListener("message", on);
    return () => removeEventListener("message", on);
  }, [ask, onClose]);
  const ready = () => {
    const n = page();
    n?.set("listening"); n?.turn("nova", "Hi, I'm NOVA. I float over whatever you're doing. Try “make a note: buy milk” or “what can you do?”"); n?.set("speaking");
    setTimeout(() => n?.set("listening"), 2500);
    (ref.current?.contentWindow)?.dispatchEvent(new KeyboardEvent("keydown", { key: "/" }));   // the same key that opens the type box on the desktop
  };
  return <iframe ref={ref} src="/nova-overlay.html" title="NOVA assistant" onLoad={ready} className="fixed z-[70] border-0" style={{ left: f.x, top: f.y, width: f.w, height: f.h, background: "transparent", colorScheme: "normal" }} />;
}

const clock = (s: number) => `${String(Math.floor(s / 60)).padStart(2, "0")}:${String(s % 60).padStart(2, "0")}`;
function Recorder({ x, onClose }: { x: number; onClose: () => void }) {
  const [on, setOn] = useState(false), [secs, setSecs] = useState(0), [bars, setBars] = useState<number[]>(() => new Array(14).fill(0.15));
  useEffect(() => {
    if (!on) return;
    const t = setInterval(() => { setSecs((n) => n + 1); }, 1000);
    const v = setInterval(() => setBars((b) => b.map((_, i) => 0.15 + Math.abs(Math.sin(Date.now() / 220 + i * 0.9)) * 0.85 * Math.random())), 120);
    return () => { clearInterval(t); clearInterval(v); };
  }, [on]);
  const toggle = () => {
    if (on) { void api("meeting.stop").catch(() => {}); } else { setSecs(0); void api("meeting.start", { title: "Floating recorder demo" }).catch(() => {}); }
    setOn(!on);
  };
  return (
    <FloatWindow title="Meeting recorder" x={x} y={150} w={320} onClose={onClose}>
      <div className="flex items-center gap-3 p-3">
        <button onClick={toggle} aria-label={on ? "Stop recording" : "Start recording"} className={`grid h-11 w-11 shrink-0 cursor-pointer place-items-center rounded-full ${on ? "bg-danger/80" : "bg-white/15"} shadow-inner`}>
          {on ? <span className="h-3.5 w-3.5 rounded-[3px] bg-white" /> : <span className="h-4 w-4 rounded-full bg-[#ff4d5e]" />}
        </button>
        <div className="min-w-0 flex-1">
          <div className="flex items-center gap-2 text-[12px] font-semibold uppercase tracking-[.14em]"><span className={`h-2 w-2 rounded-full ${on ? "animate-pulse bg-danger" : "bg-white/40"}`} />{on ? "Recording" : "Ready"}<span className="ml-auto font-mono text-[13px] tracking-normal">{clock(secs)}</span></div>
          <div className="mt-2 flex h-6 items-end gap-[3px]" aria-hidden>{bars.map((b, i) => <span key={i} className="w-[5px] rounded-full bg-accent/80 transition-[height] duration-100" style={{ height: `${Math.round((on ? b : 0.12) * 100)}%` }} />)}</div>
        </div>
      </div>
      <p className="border-t border-white/10 px-4 py-2 text-[11px] text-white/60">Live notes and the transcript appear in Meeting while you record.</p>
    </FloatWindow>
  );
}

const CODE = ["export function plan(tasks: Task[]) {", "  return tasks", "    .filter((t) => !t.done)", "    .sort(byDue)", "    .slice(0, 5);", "}", "", "// NOVA floats above this window,", "// so you never leave your editor."];
function Space({ onBack }: { onBack: () => void }) {
  const [now, setNow] = useState(() => new Date());
  useEffect(() => { const t = setInterval(() => setNow(new Date()), 30_000); return () => clearInterval(t); }, []);
  return (
    <div className="fixed inset-0 z-[60] overflow-hidden bg-black" role="dialog" aria-label="Desktop view: floating tabs over a Linux desktop">
      <div className="absolute inset-0 bg-cover bg-center" style={{ backgroundImage: "url(/backgrounds/holographic-layers.jpg)" }} />
      <div className="absolute inset-0 bg-black/35" />
      <div className="glass absolute right-[5%] top-[22%] hidden w-[min(520px,48vw)] rounded-2xl p-0 md:block">
        <div className="flex items-center gap-2 border-b border-white/10 px-4 py-2 text-[12px] text-white/70"><span className="h-2.5 w-2.5 rounded-full bg-[#ff5f57]" /><span className="h-2.5 w-2.5 rounded-full bg-[#febc2e]" /><span className="h-2.5 w-2.5 rounded-full bg-[#28c840]" /><span className="ml-2">planner.ts — Code</span></div>
        <pre className="overflow-hidden p-4 font-mono text-[13px] leading-6 text-white/90">{CODE.map((l, i) => <div key={i}><span className="mr-4 select-none text-white/35">{i + 1}</span>{l}</div>)}</pre>
      </div>
      <div className="absolute left-1/2 top-5 z-[65] -translate-x-1/2 text-center">
        <p className="hero-text rounded-full border border-white/20 bg-black/45 px-4 py-1.5 text-[12px] font-semibold uppercase tracking-[.16em]">Desktop view · the floating tabs stay on top of any app</p>
      </div>
      <div className="glass absolute inset-x-3 bottom-3 z-[65] flex items-center gap-3 rounded-2xl px-4 py-2 text-[13px]">
        <img src="/nova-icon.png" alt="" className="h-6 w-6" /><span className="font-semibold tracking-[.2em]">NOVA</span>
        <span className="hidden text-white/60 sm:inline">Code · Terminal · Browser</span>
        <span className="flex-1" />
        <button onClick={onBack} className="metal-lite cursor-pointer rounded-full px-4 py-1.5">← Back to NOVA</button>
        <span className="font-mono text-white/80">{now.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}</span>
      </div>
    </div>
  );
}
