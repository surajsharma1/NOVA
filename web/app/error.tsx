"use client";
import { useEffect, useState } from "react";
import { api } from "@/lib/bridge";
import { Button } from "@/components/Button";

// A page crashed while drawing: say what happened (so it can be reported) instead of a blank screen.
export default function PageError({ error, reset }: { error: Error & { digest?: string }; reset: () => void }) {
  const [msg, setMsg] = useState("");
  useEffect(() => { console.error(error); }, [error]);
  return (
    <div className="grid h-full place-items-center p-8">
      <div className="glass max-w-xl rounded-card p-6">
        <h1 className="text-[20px] font-bold">This page hit a problem</h1>
        <p className="mt-2 text-muted">Nothing was lost. Try again; if it keeps happening, restarting NOVA usually fixes it (especially right after an update).</p>
        <pre className="mt-3 max-h-40 overflow-auto whitespace-pre-wrap rounded-btn bg-black/40 p-3 text-[12px] text-danger">{error.message || String(error)}</pre>
        <div className="mt-4 flex flex-wrap gap-2">
          <Button kind="primary" onClick={reset}>Try again</Button>
          <Button onClick={() => { location.href = "/"; }}>Go to Home</Button>
          <Button onClick={() => api("app.restart").then(() => setMsg("Restarting…")).catch((e) => setMsg(e.message))}>Restart NOVA</Button>
        </div>
        {msg && <p className="mt-2 text-[13px] text-muted">{msg}</p>}
      </div>
    </div>
  );
}
