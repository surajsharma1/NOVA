/* "Gommage": a title made of stone dust that crumbles into red petals and white flakes, then re-forms.
   Original Canvas 2D implementation (no libraries, no network). Every particle's position is a pure function of
   time, so there is no simulation state to drift and the loop never stalls. */

const SERIF = '"Cinzel", "Trajan Pro", "Marcellus", "Noto Serif Display", "Liberation Serif", Georgia, serif';
export const TITLE_FONT = SERIF;
const CYCLE = 12;            // seconds for one crumble + re-form
const FORM_RAMP = 0.9;       // seconds a particle takes to fade back in

type P = {
  tx: number; ty: number; size: number; kind: 0 | 1 | 2;   // 0 stays dust, 1 red petal, 2 white flake
  at: number; dur: number; back: number;                    // crumble start, flight length, re-form time (s in cycle)
  vx: number; vy: number; sway: number; ph: number; spin: number; shade: number; delay: number;
};

function sprite(color: string, w: number, h: number) {
  const c = document.createElement("canvas");
  c.width = 32; c.height = 32;
  const g = c.getContext("2d")!;
  g.translate(16, 16);
  g.fillStyle = color;
  g.beginPath();
  g.moveTo(-w, 0);
  g.quadraticCurveTo(0, -h * 1.5, w, 0);
  g.quadraticCurveTo(0, h * 1.5, -w, 0);
  g.fill();
  return c;
}

export function startGommage(canvas: HTMLCanvasElement, text: string) {
  const ctx = canvas.getContext("2d")!;
  const reduced = matchMedia("(prefers-reduced-motion: reduce)").matches;
  const dpr = Math.min(window.devicePixelRatio || 1, 1.5);
  const petal = sprite("#d1262f", 13, 6), petalDark = sprite("#7a1218", 13, 6), flake = sprite("#f4f1ea", 10, 4);
  let W = 0, H = 0, parts: P[] = [], minX = 0, maxX = 1;
  const t0 = performance.now();           // the title starts whole, then begins to crumble
  let burstAt = -1, stopped = false, raf = 0;
  const mouse = { x: -9999, y: -9999 };

  function build() {
    const r = canvas.getBoundingClientRect();
    W = canvas.width = Math.max(2, Math.round(r.width * dpr));
    H = canvas.height = Math.max(2, Math.round(r.height * dpr));
    const off = document.createElement("canvas");
    off.width = W; off.height = H;
    const o = off.getContext("2d", { willReadFrequently: true })!;
    let fs = Math.min(W * 0.34, H * 0.34);
    o.font = `800 ${fs}px ${SERIF}`;
    const width = o.measureText(text).width;
    if (width > W * 0.84) { fs *= (W * 0.84) / width; o.font = `800 ${fs}px ${SERIF}`; }
    o.textAlign = "center"; o.textBaseline = "middle";
    o.fillStyle = "#fff";
    o.fillText(text, W / 2, H * 0.40);
    // the title font has hairline strokes (the right side of a U, the thin arms of an A) that the dust sampling drops: thicken them
    o.strokeStyle = "#fff"; o.lineJoin = "round"; o.lineWidth = Math.max(2, fs * 0.035);
    o.strokeText(text, W / 2, H * 0.40);
    const img = o.getImageData(0, 0, W, H).data;
    const step = Math.max(3, Math.round(fs / 46));
    const pts: [number, number][] = [];
    for (let y = 0; y < H; y += step) for (let x = 0; x < W; x += step) if (img[(y * W + x) * 4 + 3] > 128) pts.push([x, y]);
    minX = Math.min(...pts.map((p) => p[0])); maxX = Math.max(...pts.map((p) => p[0]));
    const span = Math.max(1, maxX - minX);
    parts = pts.map(([x, y]) => {
      const u = (x - minX) / span, k = Math.random();
      const at = 2 + u * 3.6 + Math.random() * 0.8;
      return {
        tx: x, ty: y, size: step * (0.7 + Math.random() * 0.5), kind: k < 0.5 ? 1 : k < 0.72 ? 2 : 0,
        at, dur: 2.2 + Math.random() * 1.1, back: 9.4 + u * 1.2 + Math.random() * 0.4,
        vx: (18 + Math.random() * 60) * dpr, vy: -(25 + Math.random() * 70) * dpr, sway: (8 + Math.random() * 22) * dpr,
        ph: Math.random() * 6.28, spin: (Math.random() - 0.5) * 6, shade: Math.random(), delay: Math.random() * 0.5,
      };
    });
  }

  function frame(now: number) {
    if (stopped) return;
    raf = requestAnimationFrame(frame);
    if (document.hidden) return;
    const t = (now - t0) / 1000, s = t % CYCLE;
    ctx.clearRect(0, 0, W, H);
    const bursting = burstAt >= 0, bt = t - burstAt;
    const R = 90 * dpr;
    for (const p of parts) {
      let age: number, alpha = 1, fly = false, speed = 1;
      if (bursting) {                                // unlock: everything crumbles at once, nothing re-forms
        age = bt - p.delay - (p.tx - minX) / (maxX - minX) * 0.35;
        speed = 2.2;
        if (age > 0) { fly = true; alpha = 1; } else age = 0;
      } else if (s >= p.at && s < p.at + p.dur) { age = s - p.at; fly = true; }
      else if (s >= p.at + p.dur && s < p.back) continue;           // gone, waiting to re-form
      else { age = 0; if (s >= p.back && s < p.back + FORM_RAMP) alpha = (s - p.back) / FORM_RAMP; }
      if (fly) {
        const life = bursting ? 2.4 : p.dur, k = age / life;
        if (k >= 1) continue;
        alpha = Math.min(1, age / 0.18) * (1 - k * k);
        const x = p.tx + p.vx * speed * age + Math.sin(age * 2.2 + p.ph) * p.sway * Math.min(1, age);
        const y = p.ty + p.vy * speed * age + Math.cos(age * 1.7 + p.ph) * p.sway * 0.4 * Math.min(1, age);
        if (p.kind === 0) {                            // dust: stone grains that drift and vanish
          ctx.globalAlpha = alpha * 0.8; ctx.fillStyle = "#b9b1a0";
          ctx.fillRect(x, y, p.size * 0.6, p.size * 0.6);
          continue;
        }
        const sc = p.size / 7 * (p.kind === 1 ? 1.4 : 0.9) * (1 - k * 0.4), a = p.ph + p.spin * age;
        ctx.globalAlpha = alpha;
        ctx.setTransform(Math.cos(a) * sc, Math.sin(a) * sc, -Math.sin(a) * sc * (0.5 + 0.5 * Math.cos(age * 3 + p.ph)), Math.cos(a) * sc, x, y);
        ctx.drawImage(p.kind === 2 ? flake : p.shade > 0.5 ? petal : petalDark, -16, -16);
        ctx.setTransform(1, 0, 0, 1, 0, 0);
        continue;
      }
      let x = p.tx, y = p.ty;
      const dx = x - mouse.x, dy = y - mouse.y, d2 = dx * dx + dy * dy;
      if (d2 < R * R) { const f = (1 - Math.sqrt(d2) / R) ** 2 * 26 * dpr, d = Math.sqrt(d2) || 1; x += dx / d * f; y += dy / d * f; }
      const lit = 0.62 + 0.38 * Math.sin(p.tx * 0.013 + t * 0.4) * 0.5 + p.shade * 0.18;
      ctx.globalAlpha = alpha;
      ctx.fillStyle = `rgb(${Math.round(196 * lit)},${Math.round(186 * lit)},${Math.round(166 * lit)})`;
      ctx.fillRect(x, y, p.size, p.size);
    }
    ctx.globalAlpha = 1;
  }

  const move = (e: PointerEvent) => { const r = canvas.getBoundingClientRect(); mouse.x = (e.clientX - r.left) * dpr; mouse.y = (e.clientY - r.top) * dpr; };
  const leave = () => { mouse.x = mouse.y = -9999; };
  const ro = new ResizeObserver(build);
  build();
  ro.observe(canvas);
  window.addEventListener("pointermove", move);
  window.addEventListener("pointerleave", leave);
  if (reduced) { /* one still frame: the formed title */ ctx.fillStyle = "#c4baa6"; parts.forEach((p) => ctx.fillRect(p.tx, p.ty, p.size, p.size)); }
  else raf = requestAnimationFrame(frame);

  return {
    burst: () => { burstAt = (performance.now() - t0) / 1000; },
    stop: () => { stopped = true; cancelAnimationFrame(raf); ro.disconnect(); window.removeEventListener("pointermove", move); window.removeEventListener("pointerleave", leave); },
  };
}
