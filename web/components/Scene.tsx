"use client";
import dynamic from "next/dynamic";
import { useEffect, useState } from "react";
import { api } from "@/lib/bridge";
import type { AppSettings } from "@/lib/types";

const SceneCanvas = dynamic(() => import("./SceneCanvas"), { ssr: false });

function hasWebGL() {
  try {
    return !!document.createElement("canvas").getContext("webgl2");
  } catch {
    return false;
  }
}

// The default backdrop is a still glow in the theme's accent colour (no GPU work at all). Settings → Appearance → Performance "Full" switches on the animated 3D one.
export function Scene() {
  const [gl, setGl] = useState<boolean | null>(null);
  useEffect(() => {
    let live = true;
    api<AppSettings>("settings.getAll").then((s) => { if (live && s.performance === "full") setGl(hasWebGL()); }).catch(() => {});
    return () => { live = false; };
  }, []);
  return (
    <div className="pointer-events-none fixed inset-0 z-0" aria-hidden>
      <div className="absolute inset-0 bg-[radial-gradient(60%_50%_at_75%_40%,color-mix(in_srgb,var(--color-accent)_22%,transparent),transparent),radial-gradient(50%_40%_at_20%_85%,color-mix(in_srgb,var(--color-accent)_10%,transparent),transparent)]" />
      {gl && <SceneCanvas />}
    </div>
  );
}
