"use client";
import { useEffect, useRef } from "react";
import type { MusicPrefs } from "@/lib/types";

type Props = { levels: React.RefObject<number[]>; real: boolean; playing: boolean; prefs: MusicPrefs; color: string; art: string | null };

const resample = (src: number[], n: number) =>
  Array.from({ length: n }, (_, i) => {
    const a = Math.floor((i / n) * src.length), b = Math.max(a + 1, Math.floor(((i + 1) / n) * src.length));
    let s = 0;
    for (let k = a; k < b; k++) s += src[k] ?? 0;
    return s / (b - a);
  });

// Fallback when real audio capture is unavailable/off: smooth pseudo-spectrum driven by time.
const fake = (t: number, n = 64) => Array.from({ length: n }, (_, i) => {
  const f = i / n;
  return Math.max(0, (0.55 - f * 0.4) * (0.5 + 0.5 * Math.sin(t * 2.1 + i * 0.5)) * (0.6 + 0.4 * Math.sin(t * 0.9 + i * 0.13)) + 0.08);
});

export function Visualizer({ levels, real, playing, prefs, color, art }: Props) {
  const ref = useRef<HTMLCanvasElement>(null);
  const live = useRef({ real, playing, prefs, color });
  live.current = { real, playing, prefs, color };
  const img = useRef<HTMLImageElement | null>(null);

  useEffect(() => {
    if (!art) { img.current = null; return; }
    const i = new Image();
    i.onload = () => { img.current = i; };
    i.src = art;
  }, [art]);

  useEffect(() => {
    const cv = ref.current!;
    const ctx = cv.getContext("2d")!;
    let raf = 0, smooth: number[] = [], spin = 0, last = performance.now();
    const fit = () => {
      const r = cv.getBoundingClientRect(), d = Math.min(window.devicePixelRatio || 1, 2);
      cv.width = r.width * d; cv.height = r.height * d;
      ctx.setTransform(d, 0, 0, d, 0, 0);
    };
    fit();
    const ro = new ResizeObserver(fit);
    ro.observe(cv);

    const frame = (now: number) => {
      raf = requestAnimationFrame(frame);
      const dt = Math.min((now - last) / 1000, 0.1);
      last = now;
      const { real, playing, prefs, color } = live.current;
      const W = cv.clientWidth, H = cv.clientHeight, t = now / 1000;
      const src = playing ? (real ? levels.current : fake(t)) : levels.current.map(() => 0.03);
      const target = resample(src.length ? src : fake(t), prefs.barCount).map((v) => Math.min(1, v * prefs.sensitivity));
      if (smooth.length !== target.length) smooth = target.map(() => 0);
      smooth = smooth.map((o, i) => (target[i] > o ? o + (target[i] - o) * 0.6 : o * prefs.smoothing + target[i] * (1 - prefs.smoothing)));
      const bass = smooth.slice(0, Math.max(2, smooth.length >> 3)).reduce((a, b) => a + b, 0) / Math.max(2, smooth.length >> 3);

      ctx.clearRect(0, 0, W, H);
      ctx.shadowBlur = prefs.glow ? 18 : 0;
      ctx.shadowColor = color;
      ctx.fillStyle = ctx.strokeStyle = color;
      const n = smooth.length, cx = W / 2, cy = H / 2, R = Math.min(W, H);

      if (prefs.style === "bars") {
        const bw = W / n, mid = prefs.mirror ? H / 2 : H;
        smooth.forEach((v, i) => {
          const h = Math.max(3, v * (prefs.mirror ? H * 0.46 : H * 0.9));
          ctx.globalAlpha = 0.45 + v * 0.55;
          ctx.beginPath();
          ctx.roundRect(i * bw + bw * 0.15, prefs.mirror ? mid - h : mid - h, bw * 0.7, prefs.mirror ? h * 2 : h, bw * 0.35);
          ctx.fill();
        });
      } else if (prefs.style === "wave") {
        const path = (sign: number) => {
          ctx.beginPath();
          ctx.moveTo(0, cy);
          smooth.forEach((v, i) => ctx.lineTo((i / (n - 1)) * W, cy - sign * v * H * 0.4 * (0.6 + 0.4 * Math.sin(t * 3 + i * 0.4))));
          ctx.lineTo(W, cy);
        };
        ctx.globalAlpha = 0.9; ctx.lineWidth = 2.5; path(1); ctx.stroke();
        if (prefs.mirror) { ctx.globalAlpha = 0.5; path(-1); ctx.stroke(); }
        ctx.globalAlpha = 0.12; path(1); ctx.fill();
      } else if (prefs.style === "rings") {
        for (let k = 0; k < 6; k++) {
          const v = smooth[Math.floor((k / 6) * n)] ?? 0;
          ctx.globalAlpha = 0.25 + v * 0.65; ctx.lineWidth = 2 + v * 5;
          ctx.beginPath(); ctx.arc(cx, cy, R * (0.1 + k * 0.07) + v * R * 0.06, 0, Math.PI * 2); ctx.stroke();
        }
      } else {
        // orb + vinyl: circular spectrum around a centre disc (vinyl spins and shows the album art)
        spin += dt * (playing ? (prefs.style === "vinyl" ? 0.9 : 0.25) : 0);
        const base = R * (prefs.style === "vinyl" ? 0.2 : 0.17) * (1 + bass * 0.18);
        ctx.lineWidth = Math.max(2, (R * 0.5) / n * 2.4); ctx.lineCap = "round";
        smooth.forEach((v, i) => {
          const a = (i / n) * Math.PI * 2 - Math.PI / 2 + (prefs.style === "orb" ? spin : 0), len = v * R * 0.2 + 3;
          ctx.globalAlpha = 0.4 + v * 0.6;
          ctx.beginPath();
          ctx.moveTo(cx + Math.cos(a) * (base + 10), cy + Math.sin(a) * (base + 10));
          ctx.lineTo(cx + Math.cos(a) * (base + 10 + len), cy + Math.sin(a) * (base + 10 + len));
          ctx.stroke();
        });
        ctx.shadowBlur = prefs.glow ? 30 : 0;
        ctx.save();
        ctx.translate(cx, cy); ctx.rotate(prefs.style === "vinyl" ? spin : 0);
        ctx.globalAlpha = 1; ctx.beginPath(); ctx.arc(0, 0, base, 0, Math.PI * 2); ctx.clip();
        if (prefs.showArt && img.current) ctx.drawImage(img.current, -base, -base, base * 2, base * 2);
        else { ctx.fillStyle = "#171A21"; ctx.fill(); }
        ctx.restore();
        if (prefs.style === "vinyl") {
          ctx.shadowBlur = 0; ctx.globalAlpha = 0.18; ctx.lineWidth = 1;
          for (let g = 1; g < 5; g++) { ctx.beginPath(); ctx.arc(cx, cy, base * (0.55 + g * 0.1), 0, Math.PI * 2); ctx.stroke(); }
          ctx.globalAlpha = 1; ctx.fillStyle = "#0F1115"; ctx.beginPath(); ctx.arc(cx, cy, base * 0.12, 0, Math.PI * 2); ctx.fill();
        }
      }
      ctx.globalAlpha = 1;
    };
    raf = requestAnimationFrame(frame);
    return () => { cancelAnimationFrame(raf); ro.disconnect(); };
  }, [levels]);

  return <canvas ref={ref} className="h-full w-full" />;
}
