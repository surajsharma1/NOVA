"use client";
import { useCallback, useEffect, useMemo, useRef } from "react";
import { CharacterCarousel } from "./threeui/CharacterCarousel";

export type Track = { key: string; title: string; artist: string; art: string };

/* ---------- what the cards show ---------- */
const note = (hueDeg: number, glyph: string) => "data:image/svg+xml;utf8," + encodeURIComponent(
  `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 190"><defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="hsl(${hueDeg} 55% 26%)"/><stop offset="1" stop-color="#0d0f18"/></linearGradient></defs>` +
  `<rect width="200" height="190" fill="url(#g)"/>${glyph}</svg>`);
const NOTE = `<g fill="none" stroke="#fff" stroke-width="7" stroke-linecap="round" stroke-linejoin="round" opacity=".9"><path d="M82 128V58l52-12v68"/><circle cx="66" cy="130" r="16" fill="#fff" fill-opacity=".15"/><circle cx="118" cy="116" r="16" fill="#fff" fill-opacity=".15"/></g>`;
const ART_NOTE = note(262, NOTE);
const ART_NEXT = note(262, `<path d="M70 60l60 35-60 35z" fill="#fff" fill-opacity=".85"/><rect x="136" y="60" width="9" height="70" rx="4" fill="#fff" fill-opacity=".85"/>`);
const ART_PREV = note(262, `<path d="M130 60l-60 35 60 35z" fill="#fff" fill-opacity=".85"/><rect x="55" y="60" width="9" height="70" rx="4" fill="#fff" fill-opacity=".85"/>`);

/* ---------- the song history (kept while NOVA is open) ----------
   Elisa does not share its queue, so NOVA learns the order from what it sees playing: Next/Previous walk along this
   list, and a song it has not seen yet is added after the current one. */
const RAIL = 9, MID = 3, REACH = 4;               // nine cards; the authored rail starts focused on card 3
const store: { hist: Track[]; ptr: number } = { hist: [], ptr: -1 };
function observe(t: Track) {
  const { hist } = store;
  if (hist[store.ptr]?.key === t.key) { hist[store.ptr] = { ...hist[store.ptr], ...t, art: t.art || hist[store.ptr].art }; return; }
  if (hist[store.ptr - 1]?.key === t.key) store.ptr--;
  else if (hist[store.ptr + 1]?.key === t.key) store.ptr++;
  else { hist.splice(store.ptr + 1); hist.push(t); store.ptr = hist.length - 1; if (hist.length > 60) { hist.shift(); store.ptr--; } }
}
const mod = (n: number) => ((n % RAIL) + RAIL) % RAIL;
const focusSlot = () => mod(store.ptr + MID);
function slots() {
  const out = new Array(RAIL);
  for (let d = -REACH; d <= REACH; d++) {
    const t = store.hist[store.ptr + d];
    out[mod(store.ptr + d + MID)] = t
      ? { key: t.key, name: t.title || "Unknown song", role: t.artist || (d === 0 ? "Now playing" : ""), art: t.art || ART_NOTE }
      : d < 0 ? { key: "", name: "Previous song", role: "Press to go back", art: ART_PREV } : { key: "", name: "Next song", role: "Press to skip", art: ART_NEXT };
  }
  return out;
}

const THEME = `<style id="nova-theme">
:root{color-scheme:dark}
html,body{background:#0f121a!important}
.stage{background:radial-gradient(70% 90% at 50% 45%,rgba(124,92,255,.22),transparent 70%),linear-gradient(180deg,#171a27,#0d0f16)!important}
.stage{cursor:default!important}
.stage::before,.stage::after{display:none!important}
.card{background:rgba(255,255,255,.07)!important;border:1px solid rgba(255,255,255,.22)!important;border-radius:16px!important;
  box-shadow:0 calc(8px + var(--focus)*16px) calc(16px + var(--focus)*28px) rgba(0,0,0,calc(.25 + var(--focus)*.25)),inset 0 1px 0 rgba(255,255,255,.35)!important}
.card::before{border:0!important}
.portrait{border-radius:11px;background:#0d0f18!important}
.portrait img{filter:none!important}
.footer{background:rgba(9,11,17,.78)!important;border-radius:11px;color:#e6e8ee!important}
.index{border-color:#8f7bff!important;color:#c3b8ff!important}
.name{color:#fff!important;font-size:12px!important;letter-spacing:.1em!important}
.role{color:#98a1b6!important;font-size:8.5px!important}
.footer{grid-template-columns:1fr!important}.index{display:none!important}
.card[data-selected="true"]{border-color:#9d8bff!important;box-shadow:0 0 0 2px rgba(157,139,255,.55),0 calc(8px + var(--focus)*16px) calc(16px + var(--focus)*28px) rgba(0,0,0,.45),inset 0 1px 0 rgba(255,255,255,.4)!important}
.card:focus-visible{box-shadow:0 0 0 3px rgba(255,255,255,.7)!important}
</style>`;



const BRIDGE = `<script id="nova-bridge">
(function(){
  var cards=[].slice.call(document.querySelectorAll(".card")), silent=false;
  cards.forEach(function(c,i){c.addEventListener("click",function(){if(!silent)parent.postMessage({novaCard:i},"*");});});
  function setCard(c,d){var n=c.querySelector(".name"),r=c.querySelector(".role"),im=c.querySelector("img");
    n.textContent=d.name;r.textContent=d.role;if(im&&d.art&&im.getAttribute("src")!==d.art)im.src=d.art;c.setAttribute("aria-label",d.name+(d.role?", "+d.role:""));}
  window.addEventListener("message",function(e){var m=e.data||{};
    if(m.novaSlots)m.novaSlots.forEach(function(d,i){if(cards[i])setCard(cards[i],d);});
    if(typeof m.novaFocus==="number"&&cards[m.novaFocus]){silent=true;cards[m.novaFocus].click();silent=false;}
    if(typeof m.novaSelected==="number")cards.forEach(function(c,i){c.dataset.selected=String(i===m.novaSelected);});});
})();
</script>`;

function adapt(html: string): string {
  const profiles = Array.from({ length: RAIL }, () => `["Loading", "", "x"]`).join(",\n        ");
  return html
    .replace(/const portraits = \{[\s\S]*?\};/, `const portraits = ${JSON.stringify({ x: ART_NOTE })};`)
    .replace(/const profiles = \[[\s\S]*?\]\.map\(/, `const profiles = [\n        ${profiles}\n      ].map(`)
    .replace(/Generated portrait of/g, "Song:")
    // rigid: the rail only moves when a song is changed. No drifting when idle, no following the cursor, no wheel or arrow-key capture.
    .replace(/state\.target = state\.base \+ Math\.sin\(idle \* 0\.00042\) \* 2\.45;/, "state.target = state.base;")
    .replace("state.target = state.base + (innerWidth < 650 ? ny * 2.2 : nx * 3.1);", "state.target = state.base;")
    .replace("state.pointerX = nx;", "state.pointerX = 0;").replace("state.pointerY = ny;", "state.pointerY = 0;")
    .replace('stage.addEventListener("wheel", (event) => {', 'stage.addEventListener("wheel", (event) => { return;')
    .replace("if (!forward && !backward) return;", "return;")
    .replace("</head>", `${THEME}</head>`)
    .replace("</body>", `${BRIDGE}</body>`);
}

const chev = (d: string) => (
  <svg viewBox="0 0 24 24" className="h-6 w-6" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" aria-hidden><path d={d} /></svg>
);

/** The song rail: the card in the middle is what is playing. The arrows (or a card) go to the previous / next song. */
export function MusicTrackCarousel({ track, onNext, onPrev }: { track: Track | null; onNext: () => unknown; onPrev: () => unknown }) {
  const host = useRef<HTMLDivElement>(null);
  const post = useCallback((msg: object) => host.current?.querySelector("iframe")?.contentWindow?.postMessage(msg, "*"), []);
  const resync = useRef<ReturnType<typeof setTimeout> | null>(null);

  const paint = useCallback(() => {
    post({ novaSlots: slots(), novaSelected: focusSlot() });
    post({ novaFocus: focusSlot() });
  }, [post]);

  // a new song (or its artwork arriving) updates the cards and moves the rail to it
  const sig = track ? `${track.key}|${track.art.length}` : "";
  useEffect(() => {
    if (track) observe(track);
    paint();
    const t = setTimeout(paint, 700);          // once more, in case the page had not finished loading
    return () => clearTimeout(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [sig, paint]);

  const later = () => { if (resync.current) clearTimeout(resync.current); resync.current = setTimeout(paint, 1800); };   // if the player did not change song, snap back
  const step = useCallback(async (d: number) => {
    const go = d > 0 ? onNext : onPrev;
    post({ novaFocus: mod(store.ptr + MID + Math.sign(d)) });           // the rail answers at once
    for (let i = 0; i < Math.abs(d); i++) { await go(); if (i < Math.abs(d) - 1) await new Promise((r) => setTimeout(r, 350)); }
    later();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [onNext, onPrev, post]);

  useEffect(() => {
    const recv = (e: MessageEvent) => {
      if (e.source !== host.current?.querySelector("iframe")?.contentWindow || typeof e.data?.novaCard !== "number") return;
      let d = mod(e.data.novaCard - focusSlot());
      if (d > REACH) d -= RAIL;
      if (d !== 0) void step(d);
    };
    window.addEventListener("message", recv);
    return () => window.removeEventListener("message", recv);
  }, [step]);

  const frame = useMemo(() => <CharacterCarousel variant="filmstrip" scale={0.4} adapt={adapt} />, []);
  const arrow = "metal-lite z-10 grid h-11 w-11 cursor-pointer place-items-center rounded-full";
  const pos = (side: "left" | "right"): React.CSSProperties => ({ position: "absolute", top: "50%", [side]: 12, marginTop: -22 });   // inline: .metal-lite sets position: relative
  return (
    <div ref={host} className="relative h-[220px] shrink-0 overflow-hidden rounded-card" style={{ colorScheme: "dark" }} role="group" aria-label="Songs">
      {frame}
      <button className={arrow} style={pos("left")} aria-label="Previous song" title="Previous song" onClick={() => step(-1)}>{chev("M15 5l-7 7 7 7")}</button>
      <button className={arrow} style={pos("right")} aria-label="Next song" title="Next song" onClick={() => step(1)}>{chev("M9 5l7 7-7 7")}</button>
    </div>
  );
}
