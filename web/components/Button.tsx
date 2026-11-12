"use client";
import { motion, type HTMLMotionProps } from "framer-motion";
import { useEffect, useState } from "react";
import { LiquidMetalButton } from "./threeui/LiquidMetalButton";

const kinds = {
  primary: "glass-accent",
  ghost: "metal-lite",
  danger: "glass-danger",
};

/* Primary actions are the authored liquid-metal pill (WebGL, one live surface each). Every live pill costs GPU time, so
   at most MAX_LIVE are drawn that way at once; the rest fall back to a flat pill. Secondary buttons use the matching
   brushed-metal CSS style so a screen never mixes several different looks. */
const MAX_LIVE = 8;
let live = 0;
function useLiveSlot(want: boolean) {
  const [ok, setOk] = useState(false);
  useEffect(() => {
    if (!want || live >= MAX_LIVE) return;
    live++; setOk(true);
    return () => { live--; };
  }, [want]);
  return ok;
}

const H = 52;          // pill height inside the iframe (px), the authored default
const K = 0.8;         // shown at 80% so it sits comfortably in forms and toolbars
const text = (c: unknown): string | null => (typeof c === "string" ? c : Array.isArray(c) && c.every((x) => typeof x === "string") ? c.join("") : null);

export function Button({ kind = "ghost", className = "", children, onClick, disabled, type, ...p }: HTMLMotionProps<"button"> & { kind?: keyof typeof kinds }) {
  const label = text(children)?.trim() ?? null;
  const small = /!h-[0-9]/.test(className);                       // dense row buttons stay flat
  const metal = useLiveSlot(!!label && label.length <= 24 && kind === "primary" && !small);
  if (metal && label) {
    const units = Math.min(3000, Math.max(1407, 820 + label.length * 94));
    const w = Math.round((units / 516) * H) + 28, h = H + 24;
    const icon = /^(new|add)\b/i.test(label);
    return (
      <span className={`relative inline-block shrink-0 align-middle ${className.replace(/\bw-full\b/, "")}`} style={{ width: Math.round(w * K), height: Math.round(h * K) }}>
        <span className={`absolute left-0 top-0 origin-top-left overflow-hidden rounded-full transition-opacity duration-150 ${disabled ? "pointer-events-none opacity-40" : ""}`}
          style={{ width: w, height: h, transform: `scale(${K})` }} aria-hidden>
          <LiquidMetalButton variant="pill" embedded iconless={!icon} text={label} onClick={() => { if (!disabled) (onClick as unknown as (() => void) | undefined)?.(); }} />
        </span>
        {/* a real button for keyboard and screen readers; it triggers the same action */}
        <button type={type ?? "button"} disabled={disabled} onClick={(e) => (onClick as unknown as ((e: unknown) => void) | undefined)?.(e)}
          className="pointer-events-none absolute inset-0 rounded-full opacity-0 focus-visible:opacity-100 focus-visible:outline focus-visible:outline-2 focus-visible:outline-white/70">
          <span className="sr-only">{label}</span>
        </button>
      </span>
    );
  }
  return (
    <motion.button whileTap={{ scale: 0.97 }} transition={{ duration: 0.15 }} type={type} disabled={disabled} onClick={onClick}
      className={`h-10 cursor-pointer rounded-full px-5 text-[14px] font-medium disabled:opacity-45 ${kinds[kind]} ${className}`}
      {...p}>{children}</motion.button>
  );
}
