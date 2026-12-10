"use client";
import { useCallback, useEffect, useRef, type ReactNode } from "react";
import { startGommage } from "@/lib/gommage";
import { GlassScene, PANE } from "./GlassScene";
import { SignUpButton } from "./threeui/SignUpButton";

/** Full-screen stage: a word crumbles into petals behind the liquid-metal button, with an optional password field.
 *  The lock screen and the private vault both use it. `burst` triggers the big crumble. */
export function GommageLogin({ title = "NOVA", heading, label = "Login", placeholder = "Admin password", hint, input = true, busy, error, onSubmit, burst, glass = false, className = "z-0", children }: {
  title?: string; heading: ReactNode; label?: string; placeholder?: string; hint?: string; input?: boolean; busy: boolean; error: string;
  onSubmit: (password: string) => void; burst: boolean; glass?: boolean; className?: string; children?: ReactNode;
}) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const api = useRef<ReturnType<typeof startGommage> | null>(null);
  const pw = useRef<HTMLInputElement>(null);
  useEffect(() => {
    if (!canvas.current) return;
    api.current = startGommage(canvas.current, title);
    return () => api.current?.stop();
  }, [title]);
  useEffect(() => { if (burst) api.current?.burst(); }, [burst]);
  useEffect(() => { if (input && !busy) pw.current?.focus(); }, [input, busy]);

  // The button's frame can take keyboard focus when it loads: any typing goes back to the field.
  useEffect(() => {
    if (!input) return;
    const redirect = (e: KeyboardEvent) => {
      if (busy || e.ctrlKey || e.metaKey || e.altKey || e.key.length !== 1 || document.activeElement === pw.current) return;
      pw.current?.focus();
    };
    window.addEventListener("keydown", redirect);
    return () => window.removeEventListener("keydown", redirect);
  }, [input, busy]);

  // The password lives only in the field: it is read at the moment of sending and the field is emptied right after.
  const submit = useCallback(() => {
    if (busy) return;
    const value = pw.current?.value ?? "";
    if (pw.current) pw.current.value = "";
    onSubmit(value);
  }, [busy, onSubmit]);
  const press = useCallback(() => { if (!busy) setTimeout(submit, 900); }, [busy, submit]);   // let the button's animation play first

  const page = (
    <div className={`fixed inset-0 ${glass ? "" : "bg-[radial-gradient(ellipse_at_50%_38%,#17110f_0%,#070607_62%,#030303_100%)]"} ${className}`} >
      <canvas ref={canvas} className="absolute inset-0 h-full w-full" />
      <div className="absolute inset-x-0 top-[52%] flex flex-col items-center gap-0 px-6 text-center">
        <p className={`text-[16px] font-bold uppercase tracking-[0.3em] ${glass ? "text-[#ececf6]" : "text-[#d8d0bc]"}`}>{heading}</p>
        {input && (
          <form className="relative z-10 mt-6 w-[min(440px,86vw)]" autoComplete="off" onSubmit={(e) => { e.preventDefault(); submit(); }}>
            <div {...(glass ? PANE : {})} className={glass ? "h-16 w-full rounded-full" : ""}>
              <input ref={pw} type="password" autoComplete="off" spellCheck={false} placeholder={placeholder} disabled={busy} aria-label={placeholder}
                className={glass
                  ? "h-full w-full rounded-full bg-transparent px-6 text-center text-[19px] font-semibold tracking-[0.25em] text-[#f1ead8] outline-none placeholder:text-[16px] placeholder:font-semibold placeholder:tracking-[0.15em] placeholder:text-[#c8c8d8] disabled:opacity-50 focus-visible:ring-2 focus-visible:ring-[#e9e2d0]/60"
                  : "h-11 w-full rounded-full border border-[#e9e2d0]/25 bg-black/40 px-5 text-center text-[16px] font-semibold tracking-[0.25em] text-[#f1ead8] shadow-[inset_0_1px_0_rgba(255,255,255,0.08)] backdrop-blur-sm placeholder:text-[14px] placeholder:font-semibold placeholder:tracking-[0.15em] placeholder:text-[#9a937f] focus:border-[#e9e2d0]/60 disabled:opacity-50"} />
            </div>
          </form>
        )}
        <div className={`relative -mt-9 overflow-hidden transition-opacity ${busy ? "opacity-70" : ""}`} style={{ width: 460, height: 230 }}>
          <div className="absolute left-1/2 top-1/2 h-[540px] w-[540px]" style={{ transform: "translate(-50%,-50%) scale(0.8)" }}>
            <SignUpButton dark label={label} onActivate={press} />
          </div>
        </div>
        <button onClick={submit} disabled={busy} className="sr-only">{label}</button>
        <p className="-mt-2 min-h-5 [text-shadow:0_1px_6px_rgba(0,0,0,0.9)] max-w-[420px] text-[14px] font-semibold normal-case tracking-normal text-[#ff8a94]">{error}</p>
        {children}
        {hint && <p className={`mt-2 text-[12px] font-semibold uppercase tracking-[0.25em] ${glass ? "text-[#9a9ab4]" : "text-[#a39c88]"}`}>{hint}</p>}
      </div>
    </div>
  );
  return glass ? <GlassScene tone="night" dim={0.2}>{page}</GlassScene> : page;
}
