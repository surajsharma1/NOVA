"use client";
// ThreeUI component, source revision per tools/threeui_sources.py. Host-boundary changes only (marked HOST) — the authored HTML is untouched.
import { useEffect, useMemo, useRef, useState, type CSSProperties } from "react";

import sourceDocument from "@/lib/threeui/sign-up-button"; // HOST: string module instead of ?raw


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

export type SignUpButtonProps = {
  className?: string;
  style?: CSSProperties;
  dark?: boolean;            // HOST: transparent page instead of the authored light-grey one
  label?: string;            // HOST: replaces the authored "SIGN UP" caption
  onActivate?: () => void;   // HOST: fired when the button inside is pressed
};

export function SignUpButton({ className = "", style, onActivate, label = "", dark = false }: SignUpButtonProps) {
  const hostRef = useRef<HTMLDivElement>(null);
  const [documentVisible, setDocumentVisible] = useState(() => (
    typeof document === "undefined" || !document.hidden
  ));
  // The authored grain generator reads layout synchronously when its script starts.
  const [hostVisible, setHostVisible] = useState(false);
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
  const source = useMemo(() => (dark ? sourceDocument.replace("</head>", '<style id="nova-dark">html,body{background:transparent!important}</style></head>') : sourceDocument).replace("</body>", `${ACTIVATE("#btn", "sign-up", label)}\n</body>`), [label, dark]);
  const frameRef = useRef<HTMLIFrameElement>(null);
  useEffect(() => {
    if (!onActivate) return undefined;
    const receive = (e: MessageEvent) => {
      if (e.source === frameRef.current?.contentWindow && e.data?.threeuiActivate === "sign-up") onActivate();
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
      className={`threeui-background sign-up-button${className ? ` ${className}` : ""}`}
      role="group"
      aria-label="Interactive Sign Up Button"
      data-state={!mounted ? "paused" : ready ? "ready" : "loading"}
      style={{
        position: "relative",
        overflow: "hidden",
        background: dark ? "transparent" : "#eeefee",
        pointerEvents: "auto",
        ...style,
      }}
    >
      {mounted ? (
        <iframe
          ref={frameRef}
          title="Sign Up Button"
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
            background: dark ? "transparent" : "#eeefee",
            pointerEvents: ready ? "auto" : "none",
          }}
        />
      ) : null}
    </div>
  );
}
