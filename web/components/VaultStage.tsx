"use client";
import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { VaultDoor, type DoorPhase } from "./VaultDoor";

/** Full-screen stage for the private vault: the 3D door with the password field under it.
 *  The password lives only in the field; it is read once on submit and the field is emptied right away. */
export function VaultStage({ phase, heading, placeholder = "Vault password", hint, input, busy, error, initialOpen, onSubmit, onOpened, children }: {
  phase: DoorPhase; heading: ReactNode; placeholder?: string; hint?: string; input: boolean; busy: boolean; error: string;
  initialOpen: boolean; onSubmit: (password: string) => void; onOpened: () => void; children?: ReactNode;
}) {
  const pw = useRef<HTMLInputElement>(null);
  const [ticks, setTicks] = useState(0);   // one dial click per key typed (the password itself is never kept)
  const opening = phase === "open";

  useEffect(() => { if (input && !busy) pw.current?.focus(); }, [input, busy]);

  // typing anywhere goes back to the field
  useEffect(() => {
    if (!input) return;
    const redirect = (e: KeyboardEvent) => {
      if (busy || e.ctrlKey || e.metaKey || e.altKey || e.key.length !== 1 || document.activeElement === pw.current) return;
      pw.current?.focus();
    };
    window.addEventListener("keydown", redirect);
    return () => window.removeEventListener("keydown", redirect);
  }, [input, busy]);

  const submit = useCallback(() => {
    if (busy) return;
    const value = pw.current?.value ?? "";
    if (pw.current) pw.current.value = "";
    onSubmit(value);
  }, [busy, onSubmit]);

  return (
    <div className="fixed inset-0 bg-[radial-gradient(ellipse_at_50%_40%,#1a1714_0%,#0a0909_62%,#030303_100%)]">
      <VaultDoor className="absolute inset-0 h-full w-full" phase={phase} ticks={ticks} initialOpen={initialOpen} onOpened={onOpened} />
      <div className={`absolute inset-x-0 bottom-0 flex flex-col items-center gap-3 px-6 pb-8 pt-16 text-center transition-opacity duration-500 ${opening ? "pointer-events-none opacity-0" : "opacity-100"}`}
        style={{ background: "linear-gradient(to top, rgba(3,3,3,0.85), rgba(3,3,3,0))" }}>
        <p className="text-[16px] font-bold uppercase tracking-[0.3em] text-[#d8d0bc]">{heading}</p>
        {input && (
          <form className="flex w-[min(380px,86vw)] items-center gap-2" autoComplete="off" onSubmit={(e) => { e.preventDefault(); submit(); }}>
            <input ref={pw} type="password" autoComplete="off" spellCheck={false} placeholder={placeholder} disabled={busy} aria-label={placeholder}
              onInput={() => setTicks((t) => t + 1)}
              className="h-11 min-w-0 flex-1 rounded-full border border-[#e9e2d0]/25 bg-black/50 px-5 text-center text-[16px] font-semibold tracking-[0.25em] text-[#f1ead8] placeholder:text-[14px] placeholder:font-semibold placeholder:tracking-[0.15em] placeholder:text-[#9a937f] focus:border-[#e9e2d0]/60 disabled:opacity-50" />
            <button type="submit" disabled={busy}
              className="h-11 cursor-pointer rounded-full border border-[#b8934d]/60 bg-[#b8934d]/15 px-6 text-[13px] font-bold uppercase tracking-[0.2em] text-[#ecd9a6] hover:bg-[#b8934d]/30 disabled:cursor-default disabled:opacity-50">
              Unlock
            </button>
          </form>
        )}
        <p className="min-h-5 max-w-[420px] text-[14px] font-semibold text-[#ff8a94]" role="alert">{error}</p>
        {children}
        {hint && <p className="text-[12px] font-semibold uppercase tracking-[0.25em] text-[#a39c88]">{hint}</p>}
      </div>
    </div>
  );
}
