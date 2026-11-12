"use client";
import flowFieldSource from "@/lib/threeui/flow-field";

/** Host for the authored Flow Field page: a sandboxed full-size iframe. Only its caption ("Flow Field") is hidden, so it doesn't sit under NOVA's own header. */
export function FlowFieldBackground() {
  return (
    <div className="threeui-background" style={{ background: "#000" }}>
      <iframe title="Flow field" srcDoc={flowFieldSource.replace("</head>", "<style>.label{display:none!important}</style></head>")} sandbox="allow-scripts" style={{ position: "absolute", inset: 0, width: "100%", height: "100%", border: 0, pointerEvents: "none" }} />
    </div>
  );
}
