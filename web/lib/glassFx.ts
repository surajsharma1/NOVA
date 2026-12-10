/* Real-looking glass for the app's own chrome (cards, dock, windows, buttons): the content behind a pane, live and animated,
   is bent at its rim like a thick slab of glass (strong edge refraction, a little colour fringing) and lit by a bright rim light.
   It is an SVG displacement filter used as a backdrop filter, so it works over the animated backgrounds, which the vendored
   `liquid-glass` scene (GlassScene.tsx, used on the login and register screens) cannot. Static: nothing here moves.
   Kept cheap on purpose (the background behind is animated, so every pane is re-filtered every frame): one displacement pass, no
   per-pane blur on small panes, and a pane count cap. Windows and panels get one native blur on top, which is cheap. */

const SELECTOR = [".glass:not(.window-body .glass):not(liquid-glass *)", ".metal-lite", ".glass-accent", ".glass-danger", ".lg", "[data-lg]"].join(",");
const MAX_PANES = 24;
const MAX_FILTER_AREA = 2_400_000;               // px²: roughly a full-HD window; anything bigger keeps the plain CSS glass
const FROST_AREA = 120_000;                      // px²: panes bigger than this (windows, panels) also frost their middle so text reads on any picture
const MAP_MAX_PIXELS = 300_000;
const SVG_NS = "http://www.w3.org/2000/svg";
const LIGHT = { x: -0.55, y: -0.83 };           // where the rim light comes from (up and to the left)

type Maps = { disp: string; rim: string };

/** Two images for a rounded rectangle: where and how far each rim pixel pushes the backdrop (red = x, green = y, 128 = none),
 *  and the rim light (white, brightest on the edges facing the light, a softer bounce on the far side). */
function buildMaps(w: number, h: number, radius: number, bezel: number): Maps | null {
  const k = Math.min(1, Math.sqrt(MAP_MAX_PIXELS / (w * h)));
  const W = Math.max(2, Math.round(w * k)), H = Math.max(2, Math.round(h * k)), r = radius * k, bz = Math.max(1, bezel * k);
  const mk = () => { const c = document.createElement("canvas"); c.width = W; c.height = H; return c; };
  const dc = mk(), rc = mk(), dx = dc.getContext("2d"), rx = rc.getContext("2d");
  if (!dx || !rx) return null;
  const di = dx.createImageData(W, H), ri = rx.createImageData(W, H), hx = W / 2, hy = H / 2;
  for (let y = 0; y < H; y++) for (let x = 0; x < W; x++) {
    const px = x + 0.5 - hx, py = y + 0.5 - hy;
    const qx = Math.abs(px) - (hx - r), qy = Math.abs(py) - (hy - r);
    const ox = Math.max(qx, 0), oy = Math.max(qy, 0), outer = Math.hypot(ox, oy);
    const depth = -(outer + Math.min(Math.max(qx, qy), 0) - r);
    const i = (y * W + x) * 4;
    let nx = 0, ny = 0, push = 0, rim = 0, shade = 0;
    if (depth >= 0 && depth < bz) {
      if (outer > 0) { nx = (ox / outer) * Math.sign(px); ny = (oy / outer) * Math.sign(py); }
      else if (qx > qy) nx = Math.sign(px); else ny = Math.sign(py);
      const t = depth / bz;
      push = Math.pow(1 - t, 1.8);
      const lit = Math.max(0, nx * LIGHT.x + ny * LIGHT.y), bounce = Math.max(0, -(nx * LIGHT.x + ny * LIGHT.y));
      const edge = Math.pow(1 - t, 4);
      rim = Math.min(1, edge * (0.12 + 0.95 * lit + 0.22 * bounce * bounce) + (depth < 1.1 * k ? 0.3 : 0));
      shade = Math.min(0.5, Math.pow(1 - t, 1.6) * 0.5 * bounce);          // the side away from the light darkens, like thick glass
    }
    di.data[i] = 128 + 127 * nx * push; di.data[i + 1] = 128 + 127 * ny * push; di.data[i + 2] = 128; di.data[i + 3] = 255;
    const bright = rim >= shade;
    ri.data[i] = ri.data[i + 1] = ri.data[i + 2] = bright ? 255 : 0; ri.data[i + 3] = Math.round(255 * (bright ? rim : shade));
  }
  dx.putImageData(di, 0, 0); rx.putImageData(ri, 0, 0);
  return { disp: dc.toDataURL(), rim: rc.toDataURL() };
}

const make = (name: string, attrs: Record<string, string>) => {
  const e = document.createElementNS(SVG_NS, name);
  for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, v);
  return e;
};
const channel = (src: string, out: string, rgb: string) => make("feColorMatrix", { in: src, type: "matrix", values: rgb, result: out });

function buildFilter(id: string, w: number, h: number, maps: Maps, scale: number): SVGFilterElement {
  const f = make("filter", { id, filterUnits: "userSpaceOnUse", x: "0", y: "0", width: String(w), height: String(h), "color-interpolation-filters": "sRGB" }) as SVGFilterElement;
  const image = (href: string, result: string) => make("feImage", { href, x: "0", y: "0", width: String(w), height: String(h), preserveAspectRatio: "none", result });
  f.append(
    image(maps.disp, "map"),
    make("feDisplacementMap", { in: "SourceGraphic", in2: "map", scale: String(Math.round(scale)), xChannelSelector: "R", yChannelSelector: "G", result: "refracted" }),
    image(maps.rim, "rim"),
    make("feComposite", { in: "rim", in2: "refracted", operator: "over" }),
  );
  return f;
}

type Pane = { id: string; w: number; h: number; ro: ResizeObserver };

/** Starts giving every glass element in the page the real-glass look, and keeps doing so as elements come, go and resize.
 *  Returns a function that undoes all of it. */
export function startGlassFx(): () => void {
  const svg = make("svg", { width: "0", height: "0", "aria-hidden": "true", focusable: "false" });
  svg.style.cssText = "position:absolute;width:0;height:0;pointer-events:none";
  const defs = make("defs", {});
  svg.append(defs);
  document.body.append(svg);
  const panes = new Map<HTMLElement, Pane>();
  let counter = 0, raf = 0;

  const apply = (el: HTMLElement) => {
    const p = panes.get(el);
    if (!p) return;
    const w = Math.round(el.offsetWidth), h = Math.round(el.offsetHeight);
    if (w < 12 || h < 12 || w * h > MAX_FILTER_AREA || (Math.abs(w - p.w) < 2 && Math.abs(h - p.h) < 2)) return;
    const raw = parseFloat(getComputedStyle(el).borderTopLeftRadius);
    const radius = Math.min(Number.isFinite(raw) ? raw : 0, Math.min(w, h) / 2);
    const bezel = Math.min(30, Math.max(9, Math.min(w, h) * 0.3));
    const maps = buildMaps(w, h, radius, bezel);
    if (!maps) return;
    defs.querySelector(`#${p.id}`)?.remove();
    defs.append(buildFilter(p.id, w, h, maps, bezel * 3.2));
    p.w = w; p.h = h;
    const look = w * h > FROST_AREA
      ? `url(#${p.id}) blur(8px) saturate(1.3)`           // windows and panels: frosted, so text reads over any picture
      : `url(#${p.id}) saturate(1.5) brightness(1.1)`;
    el.setAttribute("data-gfx", "");
    el.style.setProperty("backdrop-filter", look);
    el.style.setProperty("-webkit-backdrop-filter", look);
  };

  const scan = () => {
    raf = 0;
    for (const [el, p] of panes) if (!el.isConnected) { p.ro.disconnect(); defs.querySelector(`#${p.id}`)?.remove(); panes.delete(el); }
    document.querySelectorAll<HTMLElement>(SELECTOR).forEach((el) => {
      if (panes.has(el) || panes.size >= MAX_PANES) return;
      const ro = new ResizeObserver(() => apply(el));
      panes.set(el, { id: `gfx${++counter}`, w: 0, h: 0, ro });
      ro.observe(el);
      apply(el);
    });
  };
  const schedule = () => { if (!raf) raf = requestAnimationFrame(scan); };
  const mo = new MutationObserver(schedule);
  mo.observe(document.body, { childList: true, subtree: true });
  schedule();

  return () => {
    mo.disconnect(); cancelAnimationFrame(raf);
    for (const [el, p] of panes) { p.ro.disconnect(); el.style.removeProperty("backdrop-filter"); el.style.removeProperty("-webkit-backdrop-filter"); el.removeAttribute("data-gfx"); }
    panes.clear(); svg.remove();
  };
}
