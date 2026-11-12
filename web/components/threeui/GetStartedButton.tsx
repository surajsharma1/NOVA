"use client";
// ThreeUI component, source revision per tools/threeui_sources.py. Host-boundary changes only (marked HOST) — the authored HTML is untouched.
import { useEffect, useMemo, useRef, useState, type CSSProperties } from "react";

import getStartedButtonSource from "@/lib/threeui/get-started-button"; // HOST: string module instead of ?raw


// HOST: the authored page has no way to tell its parent it was pressed, so a tiny listener is appended (same idea as
// the bridge LiquidMetalButton already injects). It runs after the authored scripts and changes nothing in them.
const ACTIVATE = (selector: string, id: string, label: string) => `
<script id="nova-activate-bridge">
  (function () {
    var el = document.querySelector(${JSON.stringify(selector)});
    if (!el) return;
    var text = ${JSON.stringify(label)};   // HOST: the caption is content, not renderer
    if (text) { var cap = document.querySelector(".label"); if (cap) cap.textContent = text; el.setAttribute("aria-label", text); }
    var fire = function () { parent.postMessage({ threeuiActivate: ${JSON.stringify(id)} }, "*"); };
    el.addEventListener("click", fire);
    el.addEventListener("keydown", function (e) { if (e.key === "Enter" || e.key === " ") fire(); });
  })();
</script>`;

export type GetStartedButtonProps = {
  className?: string;
  style?: CSSProperties;
  label?: string;            // HOST: replaces the authored "SIGN UP" caption
  onActivate?: () => void;   // HOST: fired when the button inside is pressed
};

export function GetStartedButton({ className = "", style, onActivate, label = "" }: GetStartedButtonProps) {
  const hostRef = useRef<HTMLDivElement>(null);
  const [documentVisible, setDocumentVisible] = useState(() => (
    typeof document === "undefined" || !document.hidden
  ));
  const [hostVisible, setHostVisible] = useState(true);
  const [ready, setReady] = useState(false);

  useEffect(() => {
    const host = hostRef.current;
    if (!host || typeof IntersectionObserver === "undefined") return undefined;
    const observer = new IntersectionObserver(([entry]) => {
      setHostVisible(entry?.isIntersecting ?? true);
    }, { rootMargin: "80px" });
    observer.observe(host);
    return () => observer.disconnect();
  }, []);

  useEffect(() => {
    if (typeof document === "undefined") return undefined;
    const update = () => setDocumentVisible(!document.hidden);
    document.addEventListener("visibilitychange", update);
    return () => document.removeEventListener("visibilitychange", update);
  }, []);

  const mounted = hostVisible && documentVisible;
  const source = useMemo(() => getStartedButtonSource.replace("</body>", `${ACTIVATE(".cta", "get-started", label)}\n</body>`), [label]);
  const frameRef = useRef<HTMLIFrameElement>(null);
  useEffect(() => {
    if (!onActivate) return undefined;
    const receive = (e: MessageEvent) => {
      if (e.source === frameRef.current?.contentWindow && e.data?.threeuiActivate === "get-started") onActivate();
    };
    window.addEventListener("message", receive);
    return () => window.removeEventListener("message", receive);
  }, [onActivate]);

  useEffect(() => {
    setReady(false);
  }, [mounted]);

  return (
    <div
      ref={hostRef}
      className={`threeui-background get-started-button${className ? ` ${className}` : ""}`}
      role="group"
      aria-label="Interactive liquid-chrome Get Started button"
      data-state={!mounted ? "paused" : ready ? "ready" : "loading"}
      style={{
        position: "relative",
        overflow: "hidden",
        background: "#222225",
        pointerEvents: "auto",
        ...style,
      }}
    >
      {mounted ? (
        <iframe
          ref={frameRef}
          title="Get Started liquid-chrome button"
          srcDoc={source}
          sandbox="allow-scripts"
          loading="eager"
          onLoad={() => setReady(true)}
          style={{
            position: "absolute",
            inset: 0,
            display: "block",
            width: "100%",
            height: "100%",
            border: 0,
            background: "#222225",
            opacity: ready ? 1 : 0,
            pointerEvents: ready ? "auto" : "none",
            transition: "opacity 240ms ease-out",
          }}
        />
      ) : null}
    </div>
  );
}
