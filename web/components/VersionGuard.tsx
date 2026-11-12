"use client";
import { useEffect, useState } from "react";
import { api } from "@/lib/bridge";
import { UI_API } from "@/lib/version";
import { Button } from "./Button";

/** Shown instead of mysterious crashes when the page and the engine are different versions. */
export function VersionGuard() {
  const [mismatch, setMismatch] = useState(false);
  const [msg, setMsg] = useState("");
  useEffect(() => { api<{ api?: number }>("app.ping").then((r) => setMismatch(r.api !== UI_API)).catch(() => {}); }, []);
  if (!mismatch) return null;
  const restart = () => api("app.restart").then(() => setMsg("Restarting…")).catch((e) => setMsg(e.message));
  return (
    <div className="fixed inset-x-0 top-0 z-[70] flex items-center gap-3 bg-amber-500/95 px-5 py-2.5 text-[14px] font-medium text-black">
      <span className="flex-1">NOVA was updated while it was open, so its window and engine don’t match. Restart NOVA to finish updating{msg && ` — ${msg}`}.</span>
      <Button className="!h-8 !bg-black !text-white" onClick={restart}>Restart NOVA</Button>
    </div>
  );
}
