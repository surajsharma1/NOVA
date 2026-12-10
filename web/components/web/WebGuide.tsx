"use client";
import { useRouter } from "next/navigation";
import { motion } from "framer-motion";
import { useEffect, useRef, useState } from "react";
import { useFloat } from "./FloatingTabs";

/* A step-by-step guide to the demo. Every step is data: add an object to STEPS and it appears. `go` is the page to show, `act` an optional button. */
type Step = { go: string; title: string; text: string; act?: { label: string; run: (f: ReturnType<typeof useFloat>) => void } };

/** The vault opens when "nova" is typed on Home; the guide types it for the visitor. */
function typeNova() { for (const k of "nova") window.dispatchEvent(new KeyboardEvent("keydown", { key: k, bubbles: true })); }

const STEPS: Step[] = [
  { go: "/", title: "Home", text: "Your day at a glance: next meeting, running containers, storage, notes, projects, workflows and what's playing. Every card opens its app." },
  { go: "/assistant/", title: "Ask NOVA", text: "Type “make a note: buy milk”, “run my morning briefing” or “what can you do?”. It does the task and shows each step.", act: { label: "Float the assistant", run: (f) => { if (!f.assistant) f.toggle("assistant"); } } },
  { go: "/notes/", title: "Notes", text: "Pinned, styled, searchable notes with a live preview. The note you just asked for is here." },
  { go: "/workflows/", title: "Workflows", text: "One-click routines. Pick “Prepare for a meeting” and press Run now to watch every step happen." },
  { go: "/workspace/", title: "Calendar, tasks, files, contacts, docs", text: "A full Google-style workspace: month, week, day and agenda calendar, task lists, Drive-like files, contacts and editable docs and sheets." },
  { go: "/meeting/", title: "Meetings", text: "Record a meeting and take timestamped notes while NOVA transcribes. Try the floating recorder too.", act: { label: "Show the floating recorder", run: (f) => { if (!f.recorder) f.toggle("recorder"); } } },
  { go: "/music/", title: "Music", text: "The record-wall player: your songs as books on a shelf, with a spinning record and a live visualizer." },
  { go: "/", title: "The private vault", text: "A hidden encrypted vault. On Home, typing the word nova opens it. Any passphrase unlocks this demo vault; inside are folders, photos, videos and files.", act: { label: "Open the vault", run: () => setTimeout(typeNova, 500) } },
  { go: "/", title: "Floating tabs", text: "On the desktop app, the assistant and recorder float above every other app. Here is how that looks.", act: { label: "Show the desktop view", run: (f) => { if (!f.space) f.toggle("space"); } } },
  { go: "/", title: "Like it? Star it.", text: "NOVA is open source and built for Linux. A star on GitHub helps a lot.", act: { label: "★ Star on GitHub", run: () => window.open("https://github.com/surajsharma1/NOVA", "_blank", "noopener,noreferrer") } },
];

export function WebGuide({ onClose }: { onClose: () => void }) {
  const [i, setI] = useState(0);
  const router = useRouter(), f = useFloat();
  const step = STEPS[i];
  useEffect(() => { router.push(step.go); }, [i, step.go, router]);
  /* Ring the dock icon of the page this step is about, so the visitor sees where it lives. */
  useEffect(() => {
    const el = document.querySelector<HTMLElement>(`nav a[href="${step.go}"], a[href="${step.go}"]`);
    if (!el || step.go === "/") return;
    const prev = el.style.cssText;
    el.style.cssText += ";border-radius:18px;box-shadow:0 0 0 2px var(--accent,#8b7bff),0 0 22px 4px var(--accent,#8b7bff);animation:guidePulse 1.4s ease-in-out infinite";
    return () => { el.style.cssText = prev; };
  }, [step.go]);
  useEffect(() => { const k = (e: KeyboardEvent) => e.key === "Escape" && onClose(); window.addEventListener("keydown", k); return () => window.removeEventListener("keydown", k); }, [onClose]);
  const last = i === STEPS.length - 1;
  const bounds = useRef<HTMLDivElement>(null);
  return (
    <div ref={bounds} className="pointer-events-none fixed inset-0 z-[75]">
    <motion.aside drag dragConstraints={bounds} dragMomentum={false} dragElastic={0} whileDrag={{ cursor: "grabbing" }}
      className="pointer-events-auto absolute bottom-[118px] left-1/2 -ml-[min(290px,calc(50vw-12px))] w-[min(580px,calc(100vw-24px))] cursor-grab rounded-[24px] border border-white/20 bg-[#0d0b14]/[.94] p-5 shadow-[0_24px_70px_rgba(0,0,0,.7)] backdrop-blur-2xl" role="dialog" aria-label="Guide">
      <div className="flex items-center gap-2 text-[11px] font-semibold uppercase tracking-[.16em] text-white/70">
        <span>⠿ Drag me · Guide · step {i + 1} of {STEPS.length}</span><span className="flex-1" />
        <button aria-label="Close guide" onClick={onClose} className="grid h-6 w-6 cursor-pointer place-items-center rounded-full hover:bg-white/15">✕</button>
      </div>
      <h2 className="mt-1 text-[19px] font-bold">{step.title}</h2>
      <p className="mt-1 text-[14px] leading-relaxed text-white/85">{step.text}</p>
      <div className="mt-2 flex gap-1" aria-hidden>{STEPS.map((_, n) => <span key={n} className={`h-1 flex-1 rounded-full ${n <= i ? "bg-accent" : "bg-white/20"}`} />)}</div>
      <div className="mt-3 flex flex-wrap items-center gap-2">
        {step.act && <button className="metal-lite cursor-pointer rounded-full !border-accent px-4 py-1.5 text-[13px] font-medium" onClick={() => step.act!.run(f)}>{step.act.label}</button>}
        <span className="flex-1" />
        <button className="metal-lite cursor-pointer rounded-full px-4 py-1.5 text-[13px] disabled:opacity-40" disabled={i === 0} onClick={() => setI(i - 1)}>Back</button>
        <button className="metal-lite cursor-pointer rounded-full !border-accent px-4 py-1.5 text-[13px] font-medium" onClick={() => (last ? onClose() : setI(i + 1))}>{last ? "Finish" : "Next"}</button>
      </div>
    </motion.aside>
    </div>
  );
}
