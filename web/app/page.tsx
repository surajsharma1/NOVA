"use client";
import { motion } from "framer-motion";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState, type ReactNode } from "react";
import { useProfile } from "@/components/AuthGate";
import { Button } from "@/components/Button";
import { useDocker } from "@/components/DockerPanel";
import { Tag } from "@/components/ui";
import { api } from "@/lib/bridge";
import { mmss, useInterval } from "@/lib/hooks";
import { useNotify, useToast } from "@/lib/toast";
import type { Disk, MeetingState, MusicState, NoteItem, Project, StartResult, Workflow } from "@/lib/types";

const part = () => { const h = new Date().getHours(); return h < 5 ? "Working late" : h < 12 ? "Good morning" : h < 18 ? "Good afternoon" : "Good evening"; };
const gb = (n: number) => `${(n / 1e9).toFixed(n > 1e11 ? 0 : 1)} GB`;

const rise = { hidden: { opacity: 0, y: 22 }, show: (i: number) => ({ opacity: 1, y: 0, transition: { delay: 0.12 + i * 0.07, type: "spring" as const, stiffness: 240, damping: 26 } }) };


function Card({ i, title, to, tag, children, className = "" }: { i: number; title: string; to: string; tag?: ReactNode; children: ReactNode; className?: string }) {
  const router = useRouter();
  return (
    <motion.section custom={i} variants={rise} initial="hidden" animate="show" whileHover={{ y: -4 }}
      className={`glass group flex min-h-0 flex-col rounded-[20px] p-5 ${className}`}>
      <div className="mb-3 flex items-center gap-2">
        <h2 className="flex-1 text-[15px] font-semibold">{title}</h2>
        {tag}
        <button onClick={() => router.push(to)} className="cursor-pointer rounded-full border border-white/20 bg-white/10 px-3 py-1 text-[12px] font-medium text-ink hover:bg-white/20">Open</button>
      </div>
      <div className="min-h-0 flex-1 overflow-hidden">{children}</div>
    </motion.section>
  );
}

export default function Dashboard() {
  const router = useRouter();
  const toast = useToast(), notify = useNotify();
  const { profile } = useProfile();
  const docker = useDocker(8000);
  const [now, setNow] = useState(() => new Date());
  const [notes, setNotes] = useState<NoteItem[]>([]);
  const [projects, setProjects] = useState<Project[]>([]);
  const [workflows, setWorkflows] = useState<Workflow[]>([]);
  const [meeting, setMeeting] = useState<MeetingState | null>(null);
  const [music, setMusic] = useState<MusicState | null>(null);
  const [disks, setDisks] = useState<Disk[]>([]);
  const [ai, setAi] = useState<{ ready: boolean; provider: string; model: string } | null>(null);

  useInterval(() => setNow(new Date()), 5000);
  const fast = useCallback(() => {
    api<MeetingState>("meeting.state").then(setMeeting).catch(() => {});
    api<MusicState>("music.state").then(setMusic).catch(() => {});
  }, []);
  useEffect(() => {
    api<NoteItem[]>("notes.list", { limit: 5 }).then(setNotes).catch(toast);
    api<Project[]>("projects.list").then(setProjects).catch(toast);
    api<Workflow[]>("workflows.list").then(setWorkflows).catch(toast);
    api<{ drives: Disk[] }>("storage.disks").then((r) => setDisks(r.drives)).catch(() => {});
    api<{ ready: boolean; provider: string; model: string }>("ai.context").then(setAi).catch(() => {});
    fast();
  }, [toast, fast]);
  useInterval(fast, 4000);

  const newNote = async () => { try { const { id } = await api<{ id: number }>("notes.create"); router.push(`/notes/?id=${id}`); } catch (e) { toast(e); } };
  const startMeeting = async () => {
    router.push("/meeting/");   // the Meeting window has the title, notes and "record" (on by default) before you start
  };
  const startProject = async (p: Project) => {
    try {
      const r = await api<StartResult>("projects.start", { id: p.id });
      r.warnings.forEach(notify);
      const bad = r.steps.filter((s) => !s.ok);
      if (bad.length) toast(new Error(bad.map((s) => `${s.what}: ${s.error}`).join(" · "))); else notify(`Started ${p.name}`);
    } catch (e) { toast(e); }
  };
  const runWorkflow = async (w: Workflow) => { try { await api("workflows.run", { id: w.id }); router.push("/workflows/"); } catch (e) { toast(e); } };

  const pinned = projects.filter((p) => p.pinned);
  const shownProjects = (pinned.length ? pinned : projects).slice(0, 4);
  const running = docker?.containers.length ?? 0;
  const root = disks[0];
  const meet = meeting && meeting.state !== "idle";
  const [hh, mm] = [now.getHours(), now.getMinutes()].map((n) => String(n).padStart(2, "0"));

  return (
    <div className="h-full overflow-y-auto px-6 pb-4">
      <div className="mx-auto grid max-w-[1320px] grid-cols-4 gap-4">
        <motion.div custom={0} variants={rise} initial="hidden" animate="show" className="col-span-4 flex flex-wrap items-end gap-x-10 gap-y-3 py-2 lg:col-span-1">
          <div>
            <p className="hero-text text-[15px] font-medium text-white/90">{now.toLocaleDateString([], { weekday: "long", day: "numeric", month: "long" })}</p>
            <div className="hero-text hero-clock -ml-1 text-[104px] font-light leading-[0.95] tracking-tight [font-variant-numeric:tabular-nums]">{hh}<span className="animate-pulse text-white">:</span>{mm}</div>
            <h1 className="hero-text mt-2 text-[24px] font-bold tracking-tight">{part()}{profile?.name ? `, ${profile.name}` : ""}.</h1>
            <p className="hero-text text-[14px] font-medium text-white/85">Everything local. Everything yours.</p>
          </div>
        </motion.div>

        <motion.div custom={1} variants={rise} initial="hidden" animate="show" className="col-span-4 flex flex-col justify-end gap-3 pb-2 lg:col-span-3">
          <p className="hero-text text-[13px] font-semibold uppercase tracking-[.14em] text-white/85">Quick actions</p>
          <div className="flex flex-wrap gap-1">
            <Button kind="primary" onClick={newNote}>New note</Button>
            <Button kind="primary" onClick={startMeeting}>{meet ? "Open meeting" : "Start meeting"}</Button>
            <Button kind="primary" onClick={() => router.push("/assistant/")}>Ask assistant</Button>
          </div>
        </motion.div>

        <Card i={2} title="Meeting" to="/meeting/" tag={<Tag tone={meet ? "ok" : "muted"}>{meeting ? (meeting.state === "idle" ? "idle" : meeting.state) : "…"}</Tag>}>
          {meet ? (<><p className="truncate text-[17px] font-semibold">{meeting!.title || "Meeting"}</p><p className="mt-1 text-[34px] font-light [font-variant-numeric:tabular-nums]">{mmss(meeting!.elapsed)}</p></>)
            : <p className="text-muted">No meeting running. Start one to record, take timestamped notes and ask the assistant.</p>}
        </Card>

        <Card i={3} title="Docker" to="/docker/" tag={<Tag tone={docker?.status === "ok" ? "ok" : "muted"}>{docker?.status ?? "…"}</Tag>}>
          {docker?.status === "ok" ? (<>
            <p className="text-[34px] font-light leading-none [font-variant-numeric:tabular-nums]">{running}<span className="ml-2 text-[14px] text-muted">running</span></p>
            <div className="mt-3 grid gap-1">{docker.containers.slice(0, 3).map((c) => <span key={c.id} className="truncate text-[13px] text-ink/85">{c.name}</span>)}</div>
          </>) : <p className="text-muted">{docker?.message ?? "Checking…"}</p>}
        </Card>

        <Card i={4} title="Storage" to="/storage/" tag={root && <Tag tone={root.level === "ok" ? "ok" : "danger"}>{root.percent}% used</Tag>}>
          {root ? (<>
            <div className="h-2 overflow-hidden rounded-full bg-white/10"><motion.div className={`h-full rounded-full ${root.level === "ok" ? "bg-ok" : "bg-danger"}`} initial={{ width: 0 }} animate={{ width: `${root.percent}%` }} transition={{ duration: 0.9, delay: 0.4 }} /></div>
            <p className="mt-3 text-[13px] text-muted"><b className="text-ink">{gb(root.free)}</b> free of {gb(root.total)} on {root.mount}</p>
          </>) : <p className="text-muted">Reading disks…</p>}
        </Card>

        <Card i={5} title="Assistant" to="/assistant/" tag={<Tag tone={ai?.ready ? "ok" : "muted"}>{ai?.ready ? "ready" : "needs a key"}</Tag>}>
          {ai?.ready ? <p className="text-[13px] text-muted">Using <b className="text-ink">{ai.provider}</b> · {ai.model}. Ask anything, or listen to a call and get a suggested reply.</p>
            : <p className="text-muted">Add a free API key (OpenRouter, Gemini, Groq…) to switch it on.</p>}
        </Card>

        <Card i={6} title="Latest notes" to="/notes/" className="lg:row-span-1">
          <div className="grid gap-0.5">
            {notes.length === 0 && <p className="text-muted">No notes yet.</p>}
            {notes.map((n) => (
              <button key={n.id} onClick={() => router.push(`/notes/?id=${n.id}`)} className="flex cursor-pointer items-baseline gap-2 rounded-xl px-2.5 py-1.5 text-left transition-colors hover:bg-white/[0.07]">
                <span className="truncate text-[14px] font-medium">{n.title || "Untitled"}</span>
                {n.pinned && <span className="text-[10px] font-bold text-accent">PIN</span>}
              </button>
            ))}
          </div>
        </Card>

        <Card i={7} title={pinned.length ? "Pinned projects" : "Projects"} to="/projects/">
          <div className="grid gap-2">
            {shownProjects.length === 0 && <p className="text-muted">Create a project to launch your editor, terminals and port checks in one click.</p>}
            {shownProjects.map((p) => (
              <div key={p.id} className="flex items-center gap-2">
                <span className="flex-1 truncate text-[14px] font-medium">{p.name}</span>
                <Button kind="primary" className="!h-8 !px-3" onClick={() => startProject(p)}>Start</Button>
              </div>
            ))}
          </div>
        </Card>

        <Card i={8} title="Workflows" to="/workflows/">
          <div className="grid gap-2">
            {workflows.slice(0, 4).map((w) => (
              <div key={w.id} className="flex items-center gap-2">
                <span className="flex-1 truncate text-[14px] font-medium">{w.name}</span>
                <Button className="!h-8 !px-3" onClick={() => runWorkflow(w)}>Run</Button>
              </div>
            ))}
            {workflows.length === 0 && <p className="text-muted">Nothing here yet.</p>}
          </div>
        </Card>

        <Card i={9} title="Music" to="/music/" tag={<Tag tone={music?.status === "Playing" ? "ok" : "muted"}>{music?.online ? music.status : "No player"}</Tag>}>
          {music?.online && music.title ? (<><p className="truncate text-[16px] font-semibold">{music.title}</p><p className="truncate text-[13px] text-muted">{music.artist}</p></>)
            : <p className="text-muted">Play something in any music player or browser; NOVA shows it here with a live visualizer.</p>}
        </Card>
      </div>
    </div>
  );
}
