"use client";
import { useEffect, useState } from "react";
import { api } from "@/lib/bridge";
import { Button } from "../Button";

type Job = { state: "idle" | "running" | "done" | "failed"; message: string };

/** One click: start Docker and give this account access. The system shows its own admin-password prompt; NOVA never sees the password. */
export function FixAccess({ onDone }: { onDone: () => void }) {
  const [job, setJob] = useState<Job | null>(null);
  const [err, setErr] = useState("");
  const start = () => { setErr(""); api<Job>("docker.fixAccess").then(setJob).catch((e) => setErr(e.message)); };

  useEffect(() => {
    if (job?.state !== "running") return;
    const t = setInterval(async () => {
      try {
        const j = await api<Job>("docker.fixStatus");
        setJob(j);
        if (j.state !== "running") { clearInterval(t); onDone(); }
      } catch (e) { setErr((e as Error).message); }
    }, 1500);
    return () => clearInterval(t);
  }, [job?.state, onDone]);

  const running = job?.state === "running";
  return (
    <div className="flex flex-col items-center gap-2">
      <Button kind="primary" disabled={running} onClick={start}>{running ? "Waiting for password…" : "Fix Docker access"}</Button>
      <p className="text-[12px] text-muted/80">Asks for your administrator password, then starts Docker and adds your account to the docker group.</p>
      {job && job.state !== "idle" && <p className={`text-[13px] ${job.state === "failed" ? "text-danger" : "text-muted"}`}>{job.message}</p>}
      {err && <p className="text-[13px] text-danger">{err}</p>}
    </div>
  );
}
