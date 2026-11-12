"use client";
import { Canvas, useFrame, useThree } from "@react-three/fiber";
import { usePathname } from "next/navigation";
import { useEffect, useMemo, useRef } from "react";
import * as THREE from "three";
import { orbFragment, orbVertex } from "./orbShader";

const mouse = { x: 0, y: 0 };

function spriteTexture() {
  const c = document.createElement("canvas");
  c.width = c.height = 64;
  const g = c.getContext("2d")!;
  const grad = g.createRadialGradient(32, 32, 0, 32, 32, 32);
  grad.addColorStop(0, "rgba(255,255,255,1)");
  grad.addColorStop(0.4, "rgba(255,255,255,0.35)");
  grad.addColorStop(1, "rgba(255,255,255,0)");
  g.fillStyle = grad;
  g.fillRect(0, 0, 64, 64);
  return new THREE.CanvasTexture(c);
}

// Spiral-galaxy particle field that drifts and leans toward the cursor.
function Nebula() {
  const group = useRef<THREE.Group>(null);
  const { positions, colors, tex } = useMemo(() => {
    const n = 5500, positions = new Float32Array(n * 3), colors = new Float32Array(n * 3);
    const inner = new THREE.Color("#7c5cff"), outer = new THREE.Color("#3fc7f2"), c = new THREE.Color();
    for (let i = 0; i < n; i++) {
      const r = Math.pow(Math.random(), 1.5) * 11;
      const a = (i % 3) * ((Math.PI * 2) / 3) + r * 0.55;
      const s = () => (Math.random() - 0.5) * (0.35 + r * 0.12);
      positions.set([Math.cos(a) * r + s(), s() * 0.6, Math.sin(a) * r + s()], i * 3);
      c.copy(inner).lerp(outer, Math.min(r / 11, 1)).multiplyScalar(0.5 + Math.random() * 0.6);
      colors.set([c.r, c.g, c.b], i * 3);
    }
    return { positions, colors, tex: spriteTexture() };
  }, []);

  useFrame((_, dt) => {
    const g = group.current!;
    g.rotation.y += dt * 0.025;
    g.rotation.x = THREE.MathUtils.lerp(g.rotation.x, -0.95 + mouse.y * 0.12, 0.04);
    g.rotation.z = THREE.MathUtils.lerp(g.rotation.z, mouse.x * 0.1, 0.04);
  });

  return (
    <group ref={group} position={[0, -1.2, -3]}>
      <points>
        <bufferGeometry>
          <bufferAttribute attach="attributes-position" args={[positions, 3]} />
          <bufferAttribute attach="attributes-color" args={[colors, 3]} />
        </bufferGeometry>
        <pointsMaterial map={tex} size={0.075} vertexColors transparent depthWrite={false}
          blending={THREE.AdditiveBlending} sizeAttenuation />
      </points>
    </group>
  );
}

// Shader orb: big on Home, small and dim on other pages.
function Orb() {
  const path = usePathname();
  const mesh = useRef<THREE.Mesh>(null);
  const mat = useRef<THREE.ShaderMaterial>(null);
  const uniforms = useMemo(() => ({ uTime: { value: 0 }, uPulse: { value: 0 }, uOpacity: { value: 1 } }), []);
  const home = path === "/";

  useFrame((s, dt) => {
    const m = mesh.current!, u = mat.current!.uniforms;
    const target = home ? { x: 2.9, y: -0.2, z: -0.5, k: 1.1, o: 1 } : { x: 4.4, y: 2.4, z: -3, k: 0.55, o: 0.5 };
    const l = 1 - Math.exp(-dt * 3);
    m.position.x += (target.x + mouse.x * 0.3 - m.position.x) * l;
    m.position.y += (target.y + mouse.y * 0.2 - m.position.y) * l;
    m.position.z += (target.z - m.position.z) * l;
    m.scale.setScalar(m.scale.x + (target.k - m.scale.x) * l);
    u.uOpacity.value += (target.o - u.uOpacity.value) * l;
    u.uTime.value = s.clock.elapsedTime;
    u.uPulse.value = 0.5 + 0.5 * Math.sin(s.clock.elapsedTime * 1.3);
    m.rotation.y += dt * 0.12;
  });

  return (
    <mesh ref={mesh} position={[2.9, -0.2, -0.5]}>
      <icosahedronGeometry args={[1, 48]} />
      <shaderMaterial ref={mat} uniforms={uniforms} vertexShader={orbVertex} fragmentShader={orbFragment}
        transparent depthWrite={false} blending={THREE.AdditiveBlending} />
    </mesh>
  );
}

/** Renders at ~30 fps and not at all while the window is hidden: far less CPU/GPU than a free-running 60 fps loop. */
function Ticker() {
  const advance = useThree((s) => s.advance);
  useEffect(() => {
    const t = setInterval(() => { if (!document.hidden) advance(performance.now() / 1000); }, 33);
    return () => clearInterval(t);
  }, [advance]);
  return null;
}

export default function SceneCanvas() {
  useEffect(() => {
    const move = (e: PointerEvent) => {
      mouse.x = (e.clientX / window.innerWidth) * 2 - 1;
      mouse.y = -((e.clientY / window.innerHeight) * 2 - 1);
    };
    window.addEventListener("pointermove", move);
    return () => window.removeEventListener("pointermove", move);
  }, []);
  return (
    <Canvas frameloop="never" camera={{ position: [0, 0, 7], fov: 50 }} dpr={1} gl={{ antialias: false, alpha: true, powerPreference: "high-performance" }}>
      <Ticker />
      <Nebula />
      <Orb />
    </Canvas>
  );
}
