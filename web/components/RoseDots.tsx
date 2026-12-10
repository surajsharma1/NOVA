"use client";
import { useEffect, useRef } from "react";
import { NOVA_ICON_DATA_URL } from "@/lib/novaIcon";

const CELL = 4;            // dot grid pitch in CSS px: fine enough that petals, spiral and leaf veins all read

/** The app icon (the rose) as a dot matrix in its own colours: every grid cell gets one round dot, sized by how much ink the icon has
 *  there and coloured from it (pencil lines in light teal so they show on the dark water). */
export function RoseDots({ className = "" }: { className?: string }) {
  const ref = useRef<HTMLCanvasElement>(null);
  useEffect(() => {
    const cv = ref.current;
    if (!cv) return;
    let dead = false;
    const img = new Image();
    img.onload = () => {
      if (dead) return;
      const css = cv.clientWidth || 560, dpr = Math.min(window.devicePixelRatio || 1, 2), P = Math.round(css * dpr);
      cv.width = cv.height = P;
      // flatten the icon on white and find its drawing
      const w = img.width, h = img.height, src = document.createElement("canvas");
      src.width = w; src.height = h;
      const sx = src.getContext("2d", { willReadFrequently: true })!;
      sx.fillStyle = "#fff"; sx.fillRect(0, 0, w, h); sx.drawImage(img, 0, 0);
      const d0 = sx.getImageData(0, 0, w, h).data;
      let x0 = w, y0 = h, x1 = 0, y1 = 0;
      for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) {
        const i = (y * w + x) * 4;
        if (0.3 * d0[i] + 0.59 * d0[i + 1] + 0.11 * d0[i + 2] < 225) { x0 = Math.min(x0, x); x1 = Math.max(x1, x); y0 = Math.min(y0, y); y1 = Math.max(y1, y); }
      }
      const bw = x1 - x0 + 1, bh = y1 - y0 + 1, k = (P * 0.94) / Math.max(bw, bh);
      const fit = document.createElement("canvas");
      fit.width = fit.height = P;
      const fx = fit.getContext("2d", { willReadFrequently: true })!;
      fx.fillStyle = "#fff"; fx.fillRect(0, 0, P, P);
      fx.imageSmoothingQuality = "high";
      fx.drawImage(src, x0, y0, bw, bh, (P - bw * k) / 2, (P - bh * k) / 2, bw * k, bh * k);
      const px = fx.getImageData(0, 0, P, P).data;
      const ctx = cv.getContext("2d")!;
      const cell = CELL * dpr;
      for (let cy = 0; cy < P; cy += cell) for (let cx = 0; cx < P; cx += cell) {
        let r = 0, g = 0, b = 0, ink = 0, n = 0;
        for (let y = Math.floor(cy); y < Math.min(P, cy + cell); y++) for (let x = Math.floor(cx); x < Math.min(P, cx + cell); x++) {
          const i = (y * P + x) * 4, lum = (0.3 * px[i] + 0.59 * px[i + 1] + 0.11 * px[i + 2]) / 255, w8 = 1 - lum;
          r += px[i] * w8; g += px[i + 1] * w8; b += px[i + 2] * w8; ink += w8; n++;
        }
        const level = ink / n;
        if (level < 0.05) continue;
        r /= ink; g /= ink; b /= ink;
        const sat = Math.max(r, g, b) - Math.min(r, g, b);
        const col = sat < 40 ? [165, 225, 238] : [Math.min(255, r * 1.1 + 25), Math.min(255, g * 0.9 + 20), Math.min(255, b * 0.95 + 28)];
        ctx.fillStyle = `rgb(${col[0] | 0},${col[1] | 0},${col[2] | 0})`;
        ctx.globalAlpha = Math.min(1, 0.55 + level * 1.2);
        ctx.beginPath();
        ctx.arc(cx + cell / 2, cy + cell / 2, (cell / 2 - 0.2) * Math.min(1, 0.3 + Math.sqrt(level) * 1.1), 0, Math.PI * 2);
        ctx.fill();
      }
    };
    img.src = NOVA_ICON_DATA_URL;
    return () => { dead = true; };
  }, []);
  return <canvas ref={ref} className={className} aria-hidden />;
}
