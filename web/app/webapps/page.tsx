"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import { Button } from "@/components/Button";
import { Empty, Page, inputCls } from "@/components/ui";
import { api } from "@/lib/bridge";
import { useNotify, useToast } from "@/lib/toast";

type WebApp = { id: string; name: string; url: string; host: string; open: boolean; chrome: boolean };
type Info = { title: string; url: string };
const DOCK_ROOM = 96;            // the Dock floats over the bottom of the window: the browser view must end above it (not in full screen)
const INFO_EVERY_MS = 1000;

const hue = (s: string) => [...s].reduce((h, c) => (h * 31 + c.charCodeAt(0)) % 360, 7);
const svg = (d: React.ReactNode) => <svg viewBox="0 0 24 24" className="h-4 w-4" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden>{d}</svg>;
const Tool = ({ label, onClick, children, disabled, danger }: { label: string; onClick: () => void; children: React.ReactNode; disabled?: boolean; danger?: boolean }) => (
  <button type="button" title={label} aria-label={label} disabled={disabled} onClick={onClick}
    className={`grid h-8 w-8 shrink-0 place-items-center rounded-full border border-white/12 bg-white/[0.06] text-ink/85 transition hover:bg-white/[0.14] disabled:opacity-40 ${danger ? "hover:!bg-danger/30 hover:text-danger" : ""}`}>{children}</button>
);

function AppIcon({ app, onOpen, onRemove, sure }: { app: WebApp; onOpen: () => void; onRemove: () => void; sure: boolean }) {
  return (
    <div className="group relative flex flex-col items-center gap-2 rounded-card p-3 transition hover:bg-white/[0.07]">
      <button type="button" onClick={onOpen} className="flex flex-col items-center gap-2 outline-none focus-visible:ring-2 focus-visible:ring-accent/60 rounded-card" aria-label={`Open ${app.name}`}>
        <span className="relative grid h-[76px] w-[76px] place-items-center rounded-[22px] border border-white/15 text-[30px] font-semibold text-white shadow-lg"
          style={{ background: `linear-gradient(145deg, hsl(${hue(app.name)} 55% 42%), hsl(${(hue(app.name) + 40) % 360} 55% 28%))` }}>
          {app.name.slice(0, 1).toUpperCase()}
          {app.open && <span className="absolute -right-1 -top-1 h-3 w-3 rounded-full border-2 border-[#0b0c10] bg-ok" title="Open" />}
        </span>
        <span className="max-w-[110px] truncate text-[13px] font-medium">{app.name}</span>
        <span className="-mt-1.5 max-w-[110px] truncate text-[11px] text-muted">{app.host}</span>
      </button>
      <button type="button" onClick={onRemove} title={sure ? "Click again to remove" : "Remove"} aria-label={`Remove ${app.name}`}
        className={`absolute right-1 top-1 rounded-full px-1.5 text-[12px] transition ${sure ? "bg-danger/30 text-danger" : "text-muted opacity-0 hover:text-ink group-hover:opacity-100 focus:opacity-100"}`}>{sure ? "Sure?" : "✕"}</button>
    </div>
  );
}

export default function WebAppsPage() {
  const toast = useToast(), notify = useNotify();
  const [apps, setApps] = useState<WebApp[] | null>(null);
  const [sel, setSel] = useState<string | null>(null);
  const [full, setFull] = useState(false);
  const [adding, setAdding] = useState(false);
  const [name, setName] = useState(""), [url, setUrl] = useState("");
  const [sure, setSure] = useState<string | null>(null);
  const [info, setInfo] = useState<Info>({ title: "", url: "" });
  const [typed, setTyped] = useState<string | null>(null);          // text being edited in the address bar (null = show the page's title)
  const hole = useRef<HTMLDivElement>(null);

  const load = useCallback(() => api<WebApp[]>("webapps.list").then(setApps).catch((e) => { toast(e); setApps([]); }), [toast]);
  useEffect(() => { void load(); }, [load]);

  // ?open=<id> (a voice command or a link) opens that app straight away; otherwise you land on the icons
  useEffect(() => {
    if (!apps) return;
    const want = new URLSearchParams(window.location.search).get("open");
    if (want) setSel((cur) => cur ?? (apps.find((a) => a.id === want)?.id ?? null));
  }, [apps]);

  // keep the native browser view exactly on top of the placeholder
  const place = useCallback(() => {
    const el = hole.current;
    if (!el || !sel) return;
    const r = el.getBoundingClientRect();
    void api("webapps.show", { id: sel, x: Math.round(r.left) + 1, y: Math.round(r.top) + 1, w: Math.round(r.width) - 2, h: Math.round(r.height) - 2 }).catch(toast);
  }, [sel, toast]);
  useEffect(() => {
    if (!sel) { void api("webapps.hide").catch(() => {}); return; }
    place();
    const ro = new ResizeObserver(place);
    if (hole.current) ro.observe(hole.current);
    window.addEventListener("resize", place);
    const settle = [120, 300, 600].map((ms) => setTimeout(place, ms));   // the page slides in for 200 ms (and full screen resizes): measure again once it has stopped
    return () => { ro.disconnect(); window.removeEventListener("resize", place); settle.forEach(clearTimeout); };
  }, [sel, full, place]);
  useEffect(() => () => { void api("webapps.hide").catch(() => {}); }, []);      // leaving the page hides the native view

  // what the open page is called and where it is: shown in the address bar
  useEffect(() => {
    if (!sel) return;
    let live = true;
    const tick = () => api<Info>("webapps.info", { id: sel }).then((i) => live && setInfo(i)).catch(() => {});
    setInfo({ title: "", url: "" }); setTyped(null);
    void tick();
    const t = setInterval(tick, INFO_EVERY_MS);
    return () => { live = false; clearInterval(t); };
  }, [sel]);

  useEffect(() => {                                   // Esc leaves full screen
    if (!full) return;
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape" && typed === null) setFull(false); };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [full, typed]);

  const choose = (id: string) => { setSel(id); setApps((l) => l && l.map((a) => (a.id === id ? { ...a, open: true } : a))); };
  const add = async () => {
    try {
      const a = await api<WebApp>("webapps.add", { name, url });
      setName(""); setUrl(""); setAdding(false); await load(); choose(a.id); notify(`${a.name} added`);
    } catch (e) { toast(e); }
  };
  const remove = async (id: string) => {
    if (sure !== id) { setSure(id); setTimeout(() => setSure((s) => (s === id ? null : s)), 3000); return; }
    try { await api("webapps.remove", { id }); if (sel === id) setSel(null); setSure(null); await load(); } catch (e) { toast(e); }
  };
  const act = (action: string) => sel && api("webapps.nav", { id: sel, action }).catch(toast);
  const closeApp = () => { if (sel) { void api("webapps.close", { id: sel }).catch(toast); } setFull(false); setSel(null); void load(); };
  const go = async () => {
    if (!sel || typed === null) return;
    try {
      const r = await api<{ result: string }>("webapps.go", { id: sel, text: typed });
      if (r.result === "invalid") notify("Type a web address of this site" + (current?.id === "browser" ? " or something to search for" : ""));
      else if (r.result === "external") notify("That's a different site: opened in your browser");
      setTyped(null);
    } catch (e) { toast(e); }
  };
  const current = apps?.find((a) => a.id === sel);
  const shown = current?.chrome ? `${current.name} · ${current.host} (Chrome, signed in with your own login)` : typed ?? (info.title ? `${current?.name} · ${info.title}` : current ? `${current.name} · ${current.host}` : "");

  const bar = current && (
    <div className="flex h-10 shrink-0 items-center gap-1.5">
      <Tool label="All web apps (keeps this one running)" onClick={() => { setFull(false); setSel(null); }}>{svg(<><rect x="4" y="4" width="6" height="6" rx="1" /><rect x="14" y="4" width="6" height="6" rx="1" /><rect x="4" y="14" width="6" height="6" rx="1" /><rect x="14" y="14" width="6" height="6" rx="1" /></>)}</Tool>
      {!current.chrome && <>
        <Tool label="Back" onClick={() => void act("back")}>{svg(<path d="M15 5l-7 7 7 7" />)}</Tool>
        <Tool label="Forward" onClick={() => void act("forward")}>{svg(<path d="M9 5l7 7-7 7" />)}</Tool>
        <Tool label="Reload" onClick={() => void act("reload")}>{svg(<><path d="M20 12a8 8 0 1 1-2.3-5.6" /><path d="M20 4v5h-5" /></>)}</Tool>
        <Tool label="Home page of this app" onClick={() => void act("home")}>{svg(<><path d="M3 11l9-7 9 7" /><path d="M5 10v10h14V10" /></>)}</Tool>
      </>}
      <form className="min-w-0 flex-1" onSubmit={(e) => { e.preventDefault(); void go(); }}>
        <input className={`${inputCls} !h-8 w-full !rounded-full !px-4 text-[13px]`} value={shown} spellCheck={false} aria-label="Address or search" readOnly={!!current.chrome}
          title={info.url}
          onFocus={(e) => { setTyped(info.url); requestAnimationFrame(() => e.target.select()); }}
          onChange={(e) => setTyped(e.target.value)}
          onBlur={() => setTyped(null)}
          onKeyDown={(e) => { if (e.key === "Escape") { setTyped(null); (e.target as HTMLInputElement).blur(); } }} />
      </form>
      <Tool label="Open in your browser" onClick={() => void api("webapps.browser", { id: current.id }).catch(toast)}>{svg(<><path d="M14 4h6v6" /><path d="M20 4l-9 9" /><path d="M18 14v5H5V6h5" /></>)}</Tool>
      <Tool label={full ? "Exit full screen (Esc)" : "Full screen"} onClick={() => setFull((f) => !f)}>
        {full ? svg(<><path d="M9 4v5H4" /><path d="M15 4v5h5" /><path d="M9 20v-5H4" /><path d="M15 20v-5h5" /></>) : svg(<><path d="M4 9V4h5" /><path d="M20 9V4h-5" /><path d="M4 15v5h5" /><path d="M20 15v5h-5" /></>)}
      </Tool>
      <Tool label="Close this app" danger onClick={closeApp}>{svg(<><path d="M6 6l12 12" /><path d="M18 6L6 18" /></>)}</Tool>
    </div>
  );

  if (sel && current) {
    const view = (
      <>
        {bar}
        <div ref={hole} className="relative min-h-0 flex-1 overflow-hidden rounded-card border border-white/10 bg-black/40" />
      </>
    );
    return full ? (
      <div className="fixed inset-0 z-[80] flex flex-col gap-2 bg-[#0b0c10] p-3">{view}</div>
    ) : (
      <Page title="Web Apps" fit><div className="flex h-full flex-col gap-2" style={{ paddingBottom: DOCK_ROOM }}>{view}</div></Page>
    );
  }

  return (
    <Page title="Web Apps" fit>
      <div className="h-full overflow-y-auto pb-28">
        {apps === null && <p className="p-3 text-muted">Loading…</p>}
        {apps && apps.length === 0 && !adding && <Empty title="Web Apps">Open any website as an app inside NOVA. Add one with its address.</Empty>}
        <div className="grid gap-2" style={{ gridTemplateColumns: "repeat(auto-fill, minmax(130px, 1fr))" }} aria-label="Your web apps">
          {apps?.map((a) => <AppIcon key={a.id} app={a} sure={sure === a.id} onOpen={() => choose(a.id)} onRemove={() => void remove(a.id)} />)}
          {apps && !adding && (
            <button type="button" onClick={() => setAdding(true)} className="flex flex-col items-center gap-2 rounded-card p-3 outline-none transition hover:bg-white/[0.07] focus-visible:ring-2 focus-visible:ring-accent/60">
              <span className="grid h-[76px] w-[76px] place-items-center rounded-[22px] border border-dashed border-white/25 text-[32px] text-muted">+</span>
              <span className="text-[13px] font-medium">Add web app</span>
            </button>
          )}
        </div>
        {adding && (
          <form className="glass mt-4 flex max-w-md flex-col gap-2 rounded-card p-4" onSubmit={(e) => { e.preventDefault(); void add(); }}>
            <input className={inputCls} placeholder="Name (e.g. Notion)" value={name} onChange={(e) => setName(e.target.value)} maxLength={40} autoFocus />
            <input className={inputCls} placeholder="Address (e.g. notion.so)" value={url} onChange={(e) => setUrl(e.target.value)} spellCheck={false} />
            <div className="flex gap-2"><Button kind="primary" type="submit" className="!h-9 flex-1">Add</Button><Button type="button" className="!h-9" onClick={() => setAdding(false)}>Cancel</Button></div>
          </form>
        )}
      </div>
    </Page>
  );
}
