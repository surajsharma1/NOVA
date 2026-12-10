"use client";
import { useEffect, useState, type ReactNode } from "react";

/* The `liquid-glass` web component (MIT, github.com/MuhammadaliMS/liquid-glass, vendored unmodified in public/vendor/liquid-glass.js so
   nothing is fetched from a CDN). It draws a backdrop and renders every descendant carrying the `glass` attribute as a refractive
   pane of glass over it. Motion is switched off in globals.css: no press stretch, no pointer pull, no glow pulse. */
declare module "react" {
  namespace JSX {
    interface IntrinsicElements { "liquid-glass": React.DetailedHTMLProps<React.HTMLAttributes<HTMLElement>, HTMLElement> & { backdrop?: string; dim?: string } }
  }
}

/** Props that mark an element as a glass pane (the attribute is not a typed DOM one). */
export const PANE = { glass: "" } as Record<string, string>;

let loading: Promise<void> | null = null;
function loadGlass(): Promise<void> {
  loading ??= new Promise((resolve) => {
    if (customElements.get("liquid-glass")) return resolve();
    const s = document.createElement("script");
    s.type = "module";
    s.src = "/vendor/liquid-glass.js";
    s.onload = () => resolve();
    s.onerror = () => resolve();      // without it the panes just stay plain (the page still works)
    document.head.appendChild(s);
  });
  return loading;
}

const TONES = {
  water: { top: "#0a3042", bottom: "#02070c", line: "150,225,240", glow: "40,150,185", boost: 2.4 },
  night: { top: "#0b0b0f", bottom: "#010101", line: "175,178,215", glow: "40,42,85", boost: 1 },
};

/** A still backdrop with soft colour and fine flowing lines, so the glass always has edges and colour to bend. */
function makeBackdrop(tone: keyof typeof TONES): string {
  const t = TONES[tone], W = 1600, H = 1000;
  const c = document.createElement("canvas");
  c.width = W; c.height = H;
  const g = c.getContext("2d");
  if (!g) return "";
  const base = g.createLinearGradient(0, 0, 0, H);
  base.addColorStop(0, t.top); base.addColorStop(1, t.bottom);
  g.fillStyle = base; g.fillRect(0, 0, W, H);
  for (const [x, y, r, a] of [[0.2, 0.3, 0.45, 0.5], [0.8, 0.7, 0.5, 0.45], [0.55, 0.15, 0.3, 0.3]] as const) {
    const rg = g.createRadialGradient(W * x, H * y, 0, W * x, H * y, W * r);
    rg.addColorStop(0, `rgba(${t.glow},${a})`); rg.addColorStop(1, `rgba(${t.glow},0)`);
    g.fillStyle = rg; g.fillRect(0, 0, W, H);
  }
  g.lineWidth = 1.4;
  for (let i = 0; i < 46; i++) {
    g.beginPath();
    const y0 = (i / 46) * H * 1.2 - H * 0.1, ph = i * 0.37;
    for (let x = 0; x <= W; x += 16) {
      const y = y0 + Math.sin(x / 210 + ph) * 46 + Math.sin(x / 83 + ph * 1.7) * 14;
      if (x === 0) g.moveTo(x, y); else g.lineTo(x, y);
    }
    g.strokeStyle = `rgba(${t.line},${(0.05 + 0.1 * Math.abs(Math.sin(i * 0.9))) * t.boost})`;
    g.stroke();
  }
  return c.toDataURL("image/jpeg", 0.92);
}

/** Full-screen glass scene: put elements with the `glass` attribute (see PANE) inside it. */
export function GlassScene({ tone = "water", dim = 0.15, children }: { tone?: keyof typeof TONES; dim?: number; children: ReactNode }) {
  const [src] = useState(() => makeBackdrop(tone));
  useEffect(() => { void loadGlass(); }, []);
  return (
    <liquid-glass backdrop={src} dim={String(dim)} style={{ position: "fixed", inset: 0, height: "100%", display: "block" }}>
      {children}
    </liquid-glass>
  );
}
