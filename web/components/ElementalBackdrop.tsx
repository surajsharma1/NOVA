"use client";
import { useEffect, useRef } from "react";
import { startElemental } from "@/lib/elemental";

type Stop = (() => void) & { burst?: () => void };

/** Full-screen water with NOVA's star under the surface (the authored "Elemental Marks" water panel). Pointer movement
 *  anywhere on the window ripples it; `burst` throws a splash. Used behind the lock screen, the vault and as a background. */
export function ElementalBackdrop({ burst = false, className = "fixed inset-0 z-0" }: { burst?: boolean; className?: string }) {
  const root = useRef<HTMLDivElement>(null);
  const stop = useRef<Stop | null>(null);
  useEffect(() => {
    const host = root.current;
    if (!host) return;
    try { stop.current = startElemental(host); } catch (e) { console.error("backdrop failed", e); }
    // the page sits above the water, so pointer events are passed down to it
    const section = host.querySelector("section");
    const send = (e: PointerEvent) => section?.dispatchEvent(new PointerEvent(e.type, { clientX: e.clientX, clientY: e.clientY, pointerId: e.pointerId, bubbles: false }));
    const types = ["pointermove", "pointerdown", "pointerup"] as const;
    types.forEach((t) => window.addEventListener(t, send, { passive: true }));
    return () => { types.forEach((t) => window.removeEventListener(t, send)); stop.current?.(); stop.current = null; };
  }, []);
  useEffect(() => { if (burst) stop.current?.burst?.(); }, [burst]);
  return (
    <div ref={root} className={`elemental flex bg-[#03080d] ${className}`} aria-hidden>
      <section data-fx="water" className="elemental-panel">
        <canvas />
        <div className="fail">WebGL2 isn’t available here</div>
      </section>
    </div>
  );
}
