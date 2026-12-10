"use client";
import { useEffect, useState } from "react";
import { Button } from "@/components/Button";
import { Card, useProfile } from "@/components/AuthGate";
import { IS_WEB } from "./webMode";

const REPO = "https://github.com/surajsharma1/NOVA";
const SEEN_KEY = "nova.web.v1.introSeen";

/* The details page shown once, right after registering. Every block below is data, so adding a section is adding an object. */
type Card = { icon: string; title: string; text: string };
type Section = { id: string; heading: string; lead?: string; cards: Card[] };

const SECTIONS: Section[] = [
  { id: "what", heading: "What NOVA is", lead: "A private AI assistant that lives on your computer, not in someone's cloud.", cards: [
    { icon: "✦", title: "One assistant, every tool", text: "Ask in plain words, or just say “Hey Nova”. It writes notes, runs workflows, reads your calendar and drafts replies, and asks before it sends, deletes or stops anything." },
    { icon: "🔒", title: "Local first", text: "Notes, meetings, projects and settings stay on your machine. Only the questions you choose to send go to the AI provider you picked." },
    { icon: "🧩", title: "Everyday apps, one window", text: "Mail, calendar, tasks, files, contacts, docs, meetings with live notes, music, Docker, storage and web apps." },
  ] },
  { id: "linux", heading: "Why NOVA is best on Linux", lead: "It uses the parts of Linux that other desktops keep closed.", cards: [
    { icon: "🎛", title: "Talks to any player", text: "Music control uses the open MPRIS standard over D-Bus, so Spotify, VLC, Elisa and browsers all just work together." },
    { icon: "🪟", title: "Floating tabs that stay put", text: "On KDE, NOVA scripts the window manager (KWin) to keep its assistant and meeting recorder floating above every other app." },
    { icon: "🎙", title: "Real audio and screen capture", text: "PipeWire and GStreamer give clean meeting recording, live transcripts and screen capture, with no extra drivers." },
    { icon: "🐳", title: "Docker and Bluetooth, natively", text: "Containers, volumes and logs come straight from the Docker daemon; Bluetooth devices come from BlueZ." },
    { icon: "🛡", title: "The system keeps the keys", text: "The lock screen checks your admin password with sudo, never stores it, and NOVA still runs as you, not as root." },
    { icon: "🆓", title: "Open and hackable", text: "Plain Python, Qt and web code you can read, change and run on any distro. No account, no telemetry." },
  ] },
  { id: "try", heading: "What to try in this demo", cards: [
    { icon: "1", title: "Ask the assistant", text: "Open Assistant and type “make a note: buy milk”, then look in Notes." },
    { icon: "2", title: "Run a workflow", text: "Workflows → Prepare for a meeting → Run now, and watch each step happen." },
    { icon: "3", title: "See the floating tabs", text: "Press “Another space” in the top bar to see the assistant and recorder floating over a desktop." },
  ] },
];

function Block({ s }: { s: Section }) {
  return (
    <section id={s.id} className="mt-7">
      <h2 className="text-[20px] font-bold tracking-tight">{s.heading}</h2>
      {s.lead && <p className="mt-1 text-[15px] text-white/80">{s.lead}</p>}
      <div className="mt-3 grid gap-2.5">
        {s.cards.map((c) => (
          <article key={c.title} className="flex gap-3 rounded-2xl border border-white/10 bg-white/[0.06] p-4">
            <div className="grid h-9 w-9 shrink-0 place-items-center rounded-full bg-accent/30 text-[15px]" aria-hidden>{c.icon}</div>
            <div className="min-w-0">
              <h3 className="text-[15px] font-semibold">{c.title}</h3>
              <p className="mt-0.5 text-[13.5px] leading-relaxed text-white/80">{c.text}</p>
            </div>
          </article>
        ))}
      </div>
    </section>
  );
}

/** Shown once after registering: what NOVA is, why it is built for Linux, and how to explore the demo. */
export function WebIntro({ children }: { children: React.ReactNode }) {
  const { profile } = useProfile();
  const [seen, setSeen] = useState<boolean | null>(null);
  useEffect(() => { try { setSeen(localStorage.getItem(SEEN_KEY) === "1"); } catch { setSeen(true); } }, []);
  const enter = () => { try { localStorage.setItem(SEEN_KEY, "1"); } catch { /* private mode: it just shows again next visit */ } setSeen(true); };
  if (!IS_WEB || seen === null || seen) return <>{children}</>;
  const actions = (
    <div className="mt-5 flex flex-wrap gap-3">
      <Button kind="primary" onClick={enter}>Enter the demo →</Button>
      <a href={REPO} target="_blank" rel="noopener noreferrer" className="metal-lite inline-flex h-10 items-center rounded-full px-5 text-[14px] font-medium">★ Star on GitHub</a>
    </div>
  );
  return (
    <Card showMark wide>
      <h1 className="text-[26px] font-bold leading-tight">You're in{profile?.name ? `, ${profile.name}` : ""}. Meet your private AI desktop.</h1>
      <p className="mt-2 text-muted">This is a live web demo of NOVA with sample data. The real app runs on your Linux computer.</p>
      {actions}
      {SECTIONS.map((s) => <Block key={s.id} s={s} />)}
      {actions}
    </Card>
  );
}
