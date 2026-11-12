"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "@/lib/bridge";
import { useInterval } from "@/lib/hooks";
import { Button } from "../Button";
import { inputCls } from "../ui";

export function LogsDialog({ name, onClose }: { name: string; onClose: () => void }) {
  const [text, setText] = useState("Loading…");
  const [tail, setTail] = useState(200);
  const [live, setLive] = useState(true);
  const [filter, setFilter] = useState("");
  const box = useRef<HTMLPreElement>(null);
  const stick = useRef(true);

  const load = useCallback(async () => {
    try {
      const r = await api<{ text: string; truncated: boolean }>("docker.logs", { id: name, tail });
      setText(r.text || "(no output yet)");
    } catch (e) { setText((e as Error).message); }
  }, [name, tail]);
  useEffect(() => { void load(); }, [load]);
  useInterval(load, live ? 2000 : null);
  useEffect(() => { if (stick.current) box.current?.scrollTo({ top: box.current.scrollHeight }); }, [text]);
  useEffect(() => {
    const esc = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", esc);
    return () => window.removeEventListener("keydown", esc);
  }, [onClose]);

  const lines = filter ? text.split("\n").filter((l) => l.toLowerCase().includes(filter.toLowerCase())).join("\n") : text;
  return (
    <div className="fixed inset-0 z-40 grid place-items-center bg-black/70 p-6" onClick={onClose}>
      <div className="glass flex h-[80vh] w-full max-w-5xl flex-col rounded-card p-4" onClick={(e) => e.stopPropagation()}>
        <div className="mb-3 flex flex-wrap items-center gap-3">
          <h2 className="flex-1 truncate text-[16px] font-semibold">Logs — {name}</h2>
          <input className={`${inputCls} !h-9 max-w-52`} placeholder="Filter lines…" value={filter} onChange={(e) => setFilter(e.target.value)} />
          <select className={`${inputCls} !h-9 !w-auto !px-2`} value={tail} onChange={(e) => setTail(Number(e.target.value))}>
            {[100, 200, 500, 1000, 2000].map((n) => <option key={n} value={n}>last {n}</option>)}</select>
          <label className="flex cursor-pointer items-center gap-1.5 text-[13px] text-muted"><input type="checkbox" checked={live} onChange={(e) => setLive(e.target.checked)} />live</label>
          <Button className="!h-9" onClick={onClose}>Close</Button>
        </div>
        <pre ref={box} onScroll={(e) => { const el = e.currentTarget; stick.current = el.scrollHeight - el.scrollTop - el.clientHeight < 40; }}
          className="min-h-0 flex-1 overflow-auto whitespace-pre-wrap break-all rounded-btn bg-black/40 p-3 font-mono text-[12px] leading-relaxed">{lines}</pre>
      </div>
    </div>
  );
}
