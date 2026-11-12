"""NOVA's logo and icon: a minimalist tattoo-style red rose seen from the front (spiral of faceted petals, bold outline,
white edge highlights) with dark hatched leaves fanned around it and a few petals drifting to the right.
Everything is real geometry (shapely) written out as plain SVG paths: no masks, no filters, so Qt, browsers and the
water effect all draw it identically.
  resources/logo.svg                 rose + leaves, transparent background (reads on light and dark)
  resources/logo-mono-dark.svg       flat one-colour version, light on dark (also logo-mono-light.svg)
  NOT made here: the app/dock icon is the supplied resources/nova.svg (see tools/make_app_icon.py)
  web/public/*.svg, web/lib/novaMark.ts   copies for the app; the mark is the flat logo (water background)
Run: python3 tools/make_icon.py        (needs shapely: pip install shapely; this tool only, NOVA itself does not need it)"""
import json
import math
import random
from pathlib import Path

from shapely import affinity
from shapely.geometry import LineString, Polygon
from shapely.ops import unary_union

ROOT = Path(__file__).resolve().parent.parent
INK = "#140507"                  # outline
RED, RED_DARK, RED_LIGHT = "#d9141f", "#7e0a13", "#f0343f"
HILITE = "#ffe9e4"


# ---------- geometry ----------
def spline(pts, closed=True, n=14):
    m, out = len(pts), []
    for i in range(m if closed else m - 1):
        p0, p1, p2, p3 = ((pts[(i - 1) % m], pts[i], pts[(i + 1) % m], pts[(i + 2) % m]) if closed
                          else (pts[max(i - 1, 0)], pts[i], pts[i + 1], pts[min(i + 2, m - 1)]))
        for k in range(n):
            t = k / n
            out.append(tuple(0.5 * (2 * p1[j] + (-p0[j] + p2[j]) * t + (2 * p0[j] - 5 * p1[j] + 4 * p2[j] - p3[j]) * t * t
                                    + (-p0[j] + 3 * p1[j] - 3 * p2[j] + p3[j]) * t ** 3) for j in (0, 1)))
    return out


def d_of(g):
    if g.is_empty:
        return ""
    d = ""
    for p in (g.geoms if hasattr(g, "geoms") else [g]):
        if p.geom_type == "Polygon":
            if p.area < 6:
                continue
            for ring in [p.exterior, *p.interiors]:
                d += "M" + "L".join(f"{x:.1f} {y:.1f}" for x, y in list(ring.coords)[:-1]) + "Z"
        elif p.geom_type == "LineString" and len(p.coords) > 1:
            d += "M" + "L".join(f"{x:.1f} {y:.1f}" for x, y in p.coords)
        elif hasattr(p, "geoms"):
            d += d_of(p)
    return d


def polar(r, a):
    return (r * math.cos(math.radians(a)), r * math.sin(math.radians(a)))


def rose_petals(R=310, n=8, seed=3):
    """Petals as offset, slightly faceted rings stacked from the outside in, each shifted a little further round the spiral:
    what shows of each ring is a thick crescent that wraps the next one. Returns [(polygon, centre, radius)], outermost first."""
    rnd = random.Random(seed)
    out, ang, c = [], rnd.uniform(0, 360), (0.0, 0.0)
    for i in range(n):
        r = R * (0.80 ** i)
        sides = 11 if i < 5 else 9
        pts = [polar(r * (1 + rnd.uniform(-0.035, 0.035) - (0.045 if k % 2 else 0)), 360 * k / sides + rnd.uniform(-6, 6)) for k in range(sides)]
        g = affinity.translate(Polygon(pts).buffer(-r * 0.03).buffer(r * 0.05).buffer(-r * 0.02), c[0], c[1])
        out.append((g, c, r))
        step = polar(r * 0.17, ang)
        c = (c[0] + step[0], c[1] + step[1])
        ang += 128 + rnd.uniform(-10, 10)
    return out


def leaf_poly(L, W, bend):
    pts = [(0, 0), (0.22 * L, -0.34 * W), (0.58 * L, -0.38 * W + bend * 0.4), (L, bend), (0.6 * L, 0.34 * W + bend * 0.4), (0.24 * L, 0.3 * W)]
    return Polygon(spline(pts)).buffer(0)


def leaves(cx, cy, rose_r, scale=1.0):
    """Seven leaves fanned around the rose: (polygon, veins[LineString], shaded-half polygon)."""
    out = []
    for k, (ang, L, W, bend) in enumerate(((-100, 440, 210, 34), (-42, 380, 200, -30), (8, 450, 220, 28), (62, 390, 205, -26),
                                           (114, 460, 215, 24), (170, 400, 205, -28), (224, 430, 215, 26))):
        L, W, bend = L * scale, W * scale, bend * scale
        base = leaf_poly(L, W, bend)
        half = Polygon([(-5, 0), (L + 5, bend * 1.0), (L + 5, W), (-5, W)])
        shade = base.intersection(half)
        veins = [LineString(spline([(0, 0), (0.5 * L, bend * 0.45), (0.92 * L, bend * 0.95)], closed=False))]
        for t in (0.2, 0.36, 0.52, 0.68, 0.82):
            px, py = t * L, bend * 0.45 * t * 1.1
            for side in (-1, 1):
                veins.append(LineString(spline([(px, py), (px + 0.1 * L, py + side * 0.13 * W), (px + 0.2 * L, py + side * 0.19 * W * (1 - 0.5 * t))], closed=False)))
        veins = [v.intersection(base.buffer(-5)) for v in veins]
        tf = lambda g: affinity.translate(affinity.rotate(g, ang, origin=(0, 0)), cx, cy)
        # start each leaf under the rose, not at its centre
        shift = lambda g: affinity.translate(g, rose_r * 0.55 * math.cos(math.radians(ang)), rose_r * 0.55 * math.sin(math.radians(ang)))
        out.append((shift(tf(base)), [shift(tf(v)) for v in veins], shift(tf(shade))))
    return out


def loose_petal(x, y, rot, size, bend=0.0):
    pts = [(0, 0), (-0.3, -0.3), (-0.44 + bend, -0.66), (-0.16, -0.95), (0.16, -0.98), (0.44 + bend, -0.68), (0.32, -0.3)]
    g = Polygon(spline([(px * size, py * size) for px, py in pts])).buffer(0)
    return affinity.translate(affinity.rotate(g, rot, origin=(0, 0)), x, y)


# ---------- drawing ----------
def defs():
    return (f'<linearGradient id="gl" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#8a8a91"/><stop offset="1" stop-color="#2a2a30"/></linearGradient>'
            f'<linearGradient id="pet" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{RED_LIGHT}"/><stop offset="0.55" stop-color="{RED}"/><stop offset="1" stop-color="{RED_DARK}"/></linearGradient>')


def draw_leaves(ls, ink_w):
    s = ""
    for base, veins, shade in ls:
        s += f'<path d="{d_of(base)}" fill="url(#gl)" stroke="{INK}" stroke-width="{ink_w}" stroke-linejoin="round"/>'
        s += f'<path d="{d_of(shade)}" fill="{INK}" opacity="0.5"/>'
        for v in veins:
            s += f'<path d="{d_of(v)}" fill="none" stroke="{INK}" stroke-width="{ink_w * 0.5:.1f}" stroke-linecap="round" opacity="0.85"/>'
    return s


def draw_rose(petals, cx, cy, ink_w, hi_w, scale=1.0, light=-125):
    grads, s = "", ""
    T = lambda g: affinity.translate(affinity.scale(g, scale, scale, origin=(0, 0)), cx, cy)
    sil = unary_union([T(g) for g, _c, _r in petals]).buffer(ink_w / 2)
    for i, (g, c, r) in enumerate(petals):
        gx, gy, gr = cx + c[0] * scale, cy + c[1] * scale, r * scale
        grads += (f'<radialGradient id="rg{i}" gradientUnits="userSpaceOnUse" cx="{gx:.1f}" cy="{gy:.1f}" r="{gr:.1f}">'
                  f'<stop offset="0.35" stop-color="{RED_DARK}"/><stop offset="0.8" stop-color="{RED}"/><stop offset="1" stop-color="{RED_LIGHT}"/></radialGradient>')
        gg = T(g)
        s += f'<path d="{d_of(gg)}" fill="url(#rg{i})" stroke="{INK}" stroke-width="{ink_w}" stroke-linejoin="round"/>'
        coords = list(gg.exterior.coords)
        lit = []
        for (x0, y0), (x1, y1) in zip(coords[:-1], coords[1:]):                      # the rim facing the light
            mx, my = (x0 + x1) / 2 - gx, (y0 + y1) / 2 - gy
            if math.cos(math.radians(math.degrees(math.atan2(my, mx)) - light)) > 0.55:
                lit.append(LineString([(gx + (x0 - gx) * 0.93, gy + (y0 - gy) * 0.93), (gx + (x1 - gx) * 0.93, gy + (y1 - gy) * 0.93)]))
        if lit:
            s += f'<path d="{d_of(unary_union(lit))}" fill="none" stroke="{HILITE}" stroke-width="{hi_w}" stroke-linecap="round" stroke-linejoin="round" opacity="0.9"/>'
    return f"<defs>{grads}</defs>" + f'<path d="{d_of(sil)}" fill="{INK}"/>' + s


def draw_loose(items, ink_w):
    return "".join(f'<path d="{d_of(g)}" fill="url(#pet)" stroke="{INK}" stroke-width="{ink_w}" stroke-linejoin="round"/>' for g in items)


def mono_rose(petals, cx, cy, scale, gap):
    g = Polygon()
    for p, _c, _r in petals:
        p = affinity.translate(affinity.scale(p, scale, scale, origin=(0, 0)), cx, cy)
        g = g.difference(p.buffer(gap)).union(p)
    return g


def mono_leaves(ls, gap):
    g = Polygon()
    for base, veins, _ in ls:
        g = g.union(base)
    for base, veins, _ in ls:
        for v in veins:
            g = g.difference(v.buffer(gap * 0.35, cap_style=1))
    return g


def svg(w, h, body, bg=None, rx=0, extra=""):
    tile = f'<rect width="{w}" height="{h}" rx="{rx}" fill="{bg}"/>' if bg else ""
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img" aria-label="NOVA">'
            f'<title>NOVA</title><defs>{defs()}{extra}</defs>{tile}{body}</svg>\n')


def main():
    petals = rose_petals()
    CX, CY, W, H = 520, 560, 1300, 1120
    ls = leaves(CX, CY, 310)
    drift = [loose_petal(*a) for a in ((960, 300, 70, 120, 0.08), (1090, 440, 100, 92, -0.06), (1170, 600, 124, 66, 0.08), (1220, 740, 140, 44, 0.0))]
    logo = draw_leaves(ls, 7) + draw_rose(petals, CX, CY, 8, 4) + draw_loose(drift, 6)

    # flat versions: rose with gaps cut between petals, leaves with veins cut out, drifting petals solid
    flat = unary_union([mono_leaves(ls, 10), mono_rose(petals, CX, CY, 1.0, 9).buffer(0)]).difference(Polygon())
    flat_rose = mono_rose(petals, CX, CY, 1.0, 9)
    leaf_flat = mono_leaves(ls, 10).difference(flat_rose.buffer(12))
    mono = unary_union([leaf_flat, flat_rose, *drift])

    def mono_svg(color):
        return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" role="img" aria-label="NOVA">'
                f'<title>NOVA</title><path fill="{color}" fill-rule="evenodd" d="{d_of(mono)}"/></svg>\n')

    # icon: the rose head only, left of centre so the petals can drift away to the right
    ICX, ICY, SC = 440, 520, 0.80
    idrift = [loose_petal(*a) for a in ((730, 290, 70, 100, 0.08), (830, 410, 100, 76, -0.06), (880, 540, 124, 52, 0.08), (900, 650, 140, 34, 0.0))]
    icon_body = draw_rose(petals, ICX, ICY, 7, 3.6, SC) + draw_loose(idrift, 5)
    _unused = ('<radialGradient id="glow" gradientUnits="userSpaceOnUse" cx="440" cy="520" r="470"><stop offset="0" stop-color="#a3141d" stop-opacity="0.5"/>'
            '<stop offset="1" stop-color="#a3141d" stop-opacity="0"/></radialGradient>')
    files = {
        "resources/logo.svg": svg(W, H, logo),
        "resources/logo-mono-dark.svg": mono_svg("#f1ead8"),
        "resources/logo-mono-light.svg": mono_svg("#1a1210"),
    }
    for rel, text in files.items():
        (ROOT / rel).write_text(text)
    pub = ROOT / "web" / "public"
    for src, dst in (("resources/logo.svg", "logo.svg"),
                     ("resources/logo-mono-dark.svg", "logo-mono-dark.svg"), ("resources/logo-mono-light.svg", "logo-mono-light.svg")):
        (pub / dst).write_text(files[src])
    (ROOT / "web" / "lib" / "novaMark.ts").write_text(
        "// Generated by tools/make_icon.py: the rose logo as a flat shape, drawn into the water effect's mask.\n"
        f"export const NOVA_MARK_SVG = {json.dumps(files['resources/logo-mono-dark.svg'])};\n")
    print("wrote logos, icons and web copies")


if __name__ == "__main__":
    main()
