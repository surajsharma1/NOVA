"use client";
import type { CSSProperties, InputHTMLAttributes } from "react";

/** A slider that matches the glass theme: a clear glass track, a purple fill up to the knob, and a round knob.
 *  Same props as <input type="range">; the fill length comes from value/min/max. */
export function Range({ style, className = "", ...p }: Omit<InputHTMLAttributes<HTMLInputElement>, "type">) {
  const min = Number(p.min ?? 0), max = Number(p.max ?? 100), v = Number(p.value ?? p.defaultValue ?? min);
  const pct = max > min ? Math.min(100, Math.max(0, ((v - min) / (max - min)) * 100)) : 0;
  return <input {...p} type="range" className={`nova-range ${className}`} style={{ "--pct": `${pct}%`, ...style } as CSSProperties} />;
}
