"use client";
import dynamic from "next/dynamic";
import { useEffect, useState } from "react";

const SceneCanvas = dynamic(() => import("./SceneCanvas"), { ssr: false });

function hasWebGL() {
  try {
    return !!document.createElement("canvas").getContext("webgl2");
  } catch {
    return false;
  }
}

// Fixed 3D backdrop; falls back to a CSS glow if WebGL is unavailable.
export function Scene() {
  const [gl, setGl] = useState<boolean | null>(null);
  useEffect(() => setGl(hasWebGL()), []);
  return (
    <div className="pointer-events-none fixed inset-0 z-0" aria-hidden>
      <div className="absolute inset-0 bg-[radial-gradient(60%_50%_at_75%_40%,rgba(124,92,255,0.18),transparent)]" />
      {gl && <SceneCanvas />}
    </div>
  );
}
