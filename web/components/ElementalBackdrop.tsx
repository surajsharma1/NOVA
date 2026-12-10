"use client";
import { useEffect, useRef } from "react";
import { startElemental } from "@/lib/elemental";
import { RoseDots } from "./RoseDots";

type Stop = (() => void) & { burst?: () => void };

/** Full-screen water with NOVA's star under the surface (the authored "Elemental Marks" water panel). Pointer movement
 *  anywhere on the window ripples it; `burst` throws a splash. Used behind the lock screen, the vault and as a background. */
export function ElementalBackdrop({ burst = false, dots = false, className = "fixed inset-0 z-0" }: { burst?: boolean; dots?: boolean; className?: string }) {
  const root = useRef<HTMLDivElement>(null);
  const stop = useRef<Stop | null>(null);
  useEffect(() => {
    const host = root.current;
    if (!host) return;
    try { stop.current = startElemental(host, { dots }); } catch (e) { console.error("backdrop failed", e); }
    // the page sits above the water, so pointer events are passed down to it
    const section = host.querySelector("section");
    const send = (e: PointerEvent) => section?.dispatchEvent(new PointerEvent(e.type, { clientX: e.clientX, clientY: e.clientY, pointerId: e.pointerId, bubbles: false }));
    const types = ["pointermove", "pointerdown", "pointerup"] as const;
    types.forEach((t) => window.addEventListener(t, send, { passive: true }));
    return () => { types.forEach((t) => window.removeEventListener(t, send)); stop.current?.(); stop.current = null; };
  }, [dots]);
  useEffect(() => { if (burst) stop.current?.burst?.(); }, [burst]);
  return (
    <div ref={root} className={`elemental flex bg-[#03080d] ${className}`} aria-hidden>
      <section data-fx="water" className="elemental-panel">
        <canvas />
        <div className="fail">WebGL2 isn’t available here</div>
      </section>
      {dots && <RoseDots className="left-[29%] pointer-events-none absolute top-1/2 h-[min(66vh,44vw)] w-[min(66vh,44vw)] -translate-x-1/2 -translate-y-1/2 drop-shadow-[0_0_18px_rgba(120,220,240,.25)]" />}
    </div>
  );
}
