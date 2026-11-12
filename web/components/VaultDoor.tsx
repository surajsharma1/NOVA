"use client";
// A 3D bank-vault door (Three.js via react-three-fiber). Idea (a dial plus bolts that draw back) borrowed from the
// "vault" figure in lucasmarkes/hairline (MIT); the geometry and animation here are NOVA's own.
//
// The door is driven by one `phase`:
//   closed  - idle; each key typed in the password field clicks the dial one detent
//   working - the password is being checked: the dial is spun back and forth, the light turns amber
//   wrong   - rejected: dial and wheel rattle, the light flashes red, everything stays shut
//   open    - accepted: dial settles, bolts draw back one by one, the wheel turns, the door swings open, the camera
//             moves in. `onOpened` fires once at the end.
import { Canvas, useFrame, useThree } from "@react-three/fiber";
import { useEffect, useMemo, useRef, type Ref } from "react";
import * as THREE from "three";
import { RoomEnvironment } from "three/examples/jsm/environments/RoomEnvironment.js";
import { VaultChamber } from "./VaultChamber";

export type DoorPhase = "closed" | "working" | "wrong" | "open";

// Colours in one place so the look can be re-themed later.
const COLORS = {
  wall: "#1c1f25", steel: "#6b737e", steelDark: "#303640", brass: "#b8934d", dialFace: "#14161a", dialInk: "#e8dfc6",
  pointer: "#d8352f", chamber: "#0b0b0d", glow: "#ffb866", closed: "#ff3b30", working: "#ffb020", open: "#35e07a",
};

const TAU = Math.PI * 2;
const R = 2.2;                 // door radius
const GAP = 0.35;              // gap between door edge and wall opening (where the bolts are seen)
const HINGE_X = R + 0.2;       // hinge distance from door centre (left side)
const BOLTS = 8;
const OPEN_S = 4.4, CLOSE_S = 2.6;   // seconds the full open / close takes
const FIT_HALF_W = 4.6, FIT_HALF_H = 3.7;   // what must stay in view (door + status panel); the camera distance is fitted to the window shape
const ROOM_Z = -7;             // where the camera looks once it moves in
const SWING = -1.7;            // radians: outward toward the viewer

const clamp01 = (x: number) => Math.min(1, Math.max(0, x));
const range = (p: number, a: number, b: number) => clamp01((p - a) / (b - a));
const ease = (x: number) => x * x * (3 - 2 * x);
const lerp = THREE.MathUtils.lerp;
const damp = THREE.MathUtils.damp;

function makeDialTexture() {
  const c = document.createElement("canvas");
  c.width = c.height = 512;
  const g = c.getContext("2d")!;
  g.fillStyle = COLORS.dialFace;
  g.fillRect(0, 0, 512, 512);
  g.strokeStyle = g.fillStyle = COLORS.dialInk;
  g.textAlign = "center";
  g.textBaseline = "middle";
  g.font = "bold 30px sans-serif";
  for (let i = 0; i < 100; i++) {
    const a = (i / 100) * TAU - Math.PI / 2, major = i % 10 === 0, mid = i % 5 === 0;
    const r0 = 250, r1 = r0 - (major ? 40 : mid ? 28 : 16);
    g.lineWidth = major ? 4 : 2;
    g.beginPath();
    g.moveTo(256 + Math.cos(a) * r0, 256 + Math.sin(a) * r0);
    g.lineTo(256 + Math.cos(a) * r1, 256 + Math.sin(a) * r1);
    g.stroke();
    if (major) g.fillText(String(i), 256 + Math.cos(a) * 190, 256 + Math.sin(a) * 190);
  }
  const t = new THREE.CanvasTexture(c);
  t.colorSpace = THREE.SRGBColorSpace;
  t.anisotropy = 8;
  return t;
}

function useMaterials() {
  return useMemo(() => ({
    wall: new THREE.MeshStandardMaterial({ color: COLORS.wall, metalness: 0.7, roughness: 0.55 }),
    steel: new THREE.MeshStandardMaterial({ color: COLORS.steel, metalness: 0.9, roughness: 0.34 }),
    dark: new THREE.MeshStandardMaterial({ color: COLORS.steelDark, metalness: 0.85, roughness: 0.5 }),
    brass: new THREE.MeshStandardMaterial({ color: COLORS.brass, metalness: 1, roughness: 0.28 }),
    lamps: [COLORS.closed, COLORS.working, COLORS.open].map((c) => new THREE.MeshStandardMaterial({ color: "#101010", emissive: c, emissiveIntensity: 0.05, roughness: 0.3 })),
    dialFace: new THREE.MeshStandardMaterial({ map: makeDialTexture(), metalness: 0.3, roughness: 0.5 }),
    pointer: new THREE.MeshStandardMaterial({ color: COLORS.pointer, emissive: COLORS.pointer, emissiveIntensity: 0.6 }),
  }), []);
}
type Mats = ReturnType<typeof useMaterials>;

/** Image-based lighting so the metal has something to reflect. */
function Environment() {
  const { gl, scene } = useThree();
  useEffect(() => {
    const pmrem = new THREE.PMREMGenerator(gl);
    const env = pmrem.fromScene(new RoomEnvironment(), 0.04).texture;
    scene.environment = env;
    scene.environmentIntensity = 0.55;
    return () => { scene.environment = null; env.dispose(); pmrem.dispose(); };
  }, [gl, scene]);
  return null;
}

function Wall({ m }: { m: Mats }) {
  const geo = useMemo(() => {
    const s = new THREE.Shape();
    s.moveTo(-5.5, -4.25); s.lineTo(5.5, -4.25); s.lineTo(5.5, 4.25); s.lineTo(-5.5, 4.25); s.closePath();
    const hole = new THREE.Path();
    hole.absarc(0, 0, R + GAP, 0, TAU, true);
    s.holes.push(hole);
    return new THREE.ExtrudeGeometry(s, { depth: 0.8, bevelEnabled: false, curveSegments: 72 });
  }, []);
  const rivets = useMemo(() => [[-5, -3.75], [5, -3.75], [-5, 3.75], [5, 3.75]], []);
  return (
    <group>
      <mesh geometry={geo} material={m.wall} position={[0, 0, -0.55]} />
      <mesh material={m.steel} position={[0, 0, 0.25]}><torusGeometry args={[R + GAP + 0.06, 0.1, 20, 96]} /></mesh>
      {rivets.map(([x, y]) => <mesh key={`${x}${y}`} material={m.dark} position={[x, y, 0.27]}><sphereGeometry args={[0.14, 16, 12]} /></mesh>)}
      {/* status panel: red = locked, amber = checking the password, green = open */}
      <mesh material={m.dark} position={[3.75, 0.2, 0.3]}><boxGeometry args={[0.78, 2.1, 0.22]} /></mesh>
      {[0.65, 0, -0.65].map((y, i) => (
        <mesh key={y} material={m.lamps[i]} position={[3.75, 0.2 + y, 0.46]}><sphereGeometry args={[0.24, 32, 20]} /></mesh>
      ))}
    </group>
  );
}

function Wheel({ m, wheelRef }: { m: Mats; wheelRef: Ref<THREE.Group> }) {
  return (
    <group ref={wheelRef} position={[0, 0, 0.6]}>
      <mesh material={m.steel} rotation={[Math.PI / 2, 0, 0]}><cylinderGeometry args={[0.55, 0.55, 0.36, 40]} /></mesh>
      <mesh material={m.steel}><torusGeometry args={[1.45, 0.09, 16, 80]} /></mesh>
      {Array.from({ length: 6 }, (_, k) => (
        <group key={k} rotation={[0, 0, (k * TAU) / 6]}>
          <mesh material={m.steel} position={[0.75, 0, 0]} rotation={[0, 0, Math.PI / 2]}><cylinderGeometry args={[0.07, 0.07, 1.5, 14]} /></mesh>
          <mesh material={m.brass} position={[1.45, 0, 0]}><sphereGeometry args={[0.15, 20, 14]} /></mesh>
        </group>
      ))}
    </group>
  );
}

function Dial({ m, dialRef }: { m: Mats; dialRef: Ref<THREE.Group> }) {
  const knurls = useMemo(() => Array.from({ length: 32 }, (_, i) => (i / 32) * TAU), []);
  return (
    <group position={[0, 0, 0.82]}>
      <group ref={dialRef}>
        {/* numbered ring on a brass bezel */}
        <mesh material={m.brass} rotation={[Math.PI / 2, 0, 0]}><cylinderGeometry args={[1.02, 1.02, 0.16, 64]} /></mesh>
        <mesh material={m.dialFace} position={[0, 0, 0.085]}><circleGeometry args={[0.95, 64]} /></mesh>
        {/* the knob you turn: knurled barrel, brass cap and a T-bar */}
        <group position={[0, 0, 0.09]}>
          <mesh material={m.dark} position={[0, 0, 0.17]} rotation={[Math.PI / 2, 0, 0]}><cylinderGeometry args={[0.5, 0.56, 0.34, 48]} /></mesh>
          {knurls.map((a) => (
            <mesh key={a} material={m.steel} position={[Math.cos(a) * 0.55, Math.sin(a) * 0.55, 0.17]} rotation={[0, 0, a]}><boxGeometry args={[0.07, 0.07, 0.34]} /></mesh>
          ))}
          <mesh material={m.brass} position={[0, 0, 0.37]} rotation={[Math.PI / 2, 0, 0]}><cylinderGeometry args={[0.4, 0.44, 0.08, 40]} /></mesh>
          <mesh material={m.brass} position={[0, 0, 0.5]}><boxGeometry args={[0.95, 0.13, 0.13]} /></mesh>
          <mesh material={m.brass} position={[0.48, 0, 0.5]}><sphereGeometry args={[0.1, 20, 14]} /></mesh>
          <mesh material={m.brass} position={[-0.48, 0, 0.5]}><sphereGeometry args={[0.1, 20, 14]} /></mesh>
          <mesh material={m.steel} position={[0, 0, 0.58]}><sphereGeometry args={[0.1, 20, 14]} /></mesh>
        </group>
      </group>
      {/* fixed pointer on the door, above the dial */}
      <mesh material={m.pointer} position={[0, 1.18, 0.12]} rotation={[0, 0, Math.PI]}><coneGeometry args={[0.1, 0.24, 3]} /></mesh>
    </group>
  );
}

function DoorBody({ m, boltRefs }: { m: Mats; boltRefs: React.RefObject<(THREE.Mesh | null)[]> }) {
  const rivets = useMemo(() => Array.from({ length: 32 }, (_, i) => (i / 32) * TAU), []);
  return (
    <group>
      <mesh material={m.dark} rotation={[Math.PI / 2, 0, 0]}><cylinderGeometry args={[R, R, 0.5, 96]} /></mesh>
      <mesh material={m.steel} position={[0, 0, 0.25]}><torusGeometry args={[R - 0.1, 0.07, 16, 96]} /></mesh>
      <mesh material={m.steel} position={[0, 0, 0.3]} rotation={[Math.PI / 2, 0, 0]}><cylinderGeometry args={[R * 0.72, R * 0.72, 0.1, 80]} /></mesh>
      <mesh material={m.brass} position={[0, 0, 0.36]}><torusGeometry args={[R * 0.72 - 0.05, 0.035, 12, 96]} /></mesh>
      {rivets.map((a) => (
        <mesh key={a} material={m.brass} position={[Math.cos(a) * (R - 0.3), Math.sin(a) * (R - 0.3), 0.26]}><sphereGeometry args={[0.07, 12, 8]} /></mesh>
      ))}
      {/* locking bolts: radial bars; drawn in by moving along their own x axis */}
      {Array.from({ length: BOLTS }, (_, i) => (
        <group key={i} rotation={[0, 0, ((i + 0.5) * TAU) / BOLTS]}>
          <mesh ref={(el) => { boltRefs.current[i] = el; }} material={m.brass} position={[R - 0.1, 0, 0]} rotation={[0, 0, Math.PI / 2]}>
            <cylinderGeometry args={[0.15, 0.15, 0.8, 24]} />
          </mesh>
        </group>
      ))}
      {[1.2, -1.2].map((y) => <mesh key={y} material={m.dark} position={[-(R + 0.08), y, 0.05]}><boxGeometry args={[0.36, 0.5, 0.2]} /></mesh>)}
    </group>
  );
}

type Live = { p: number; dial: number; t: number; phase: DoorPhase; phaseT: number; settle: number; fired: boolean; ticks: number };

function VaultScene({ phase, ticks, initialOpen, onOpened }: { phase: DoorPhase; ticks: number; initialOpen: boolean; onOpened?: () => void }) {
  const m = useMaterials();
  const group = useRef<THREE.Group>(null);
  const pivot = useRef<THREE.Group>(null);
  const wheel = useRef<THREE.Group>(null);
  const dial = useRef<THREE.Group>(null);
  const bolts = useRef<(THREE.Mesh | null)[]>([]);
  const live = useRef<Live>({ p: initialOpen ? 1 : 0, dial: 0, t: 0, phase, phaseT: 0, settle: 0, fired: initialOpen, ticks });
  const props = useRef({ phase, ticks, onOpened });
  props.current = { phase, ticks, onOpened };

  useFrame((state, dt) => {
    const s = live.current, pr = props.current;
    dt = Math.min(dt, 0.05);
    s.t += dt; s.phaseT += dt;
    if (pr.phase !== s.phase) {
      s.phase = pr.phase; s.phaseT = 0;
      if (pr.phase === "open") s.settle = Math.round(s.dial / TAU) * TAU;   // dial will come to rest on 0
    }

    // open progress p: 0 shut .. 1 wide open
    const goal = s.phase === "open" ? 1 : 0;
    const step = dt / (goal ? OPEN_S : CLOSE_S);
    s.p = goal ? Math.min(1, s.p + step) : Math.max(0, s.p - step);
    if (s.p >= 0.98 && !s.fired) { s.fired = true; pr.onOpened?.(); }
    if (s.p < 0.5) s.fired = false;
    const p = s.p;

    // dial: clicks per keystroke, hunts back and forth while checking, settles on 0 when accepted
    const rattle = s.phase === "wrong" ? Math.sin(s.phaseT * 55) * 0.09 * Math.exp(-s.phaseT * 3.5) : 0;
    const target = s.phase === "working" ? s.dial * 0 + Math.sin(s.phaseT * 1.1) * TAU * 1.2 + Math.sin(s.phaseT * 2.7) * 0.5
      : s.phase === "open" ? s.settle : pr.ticks * (TAU / 24);
    s.dial = damp(s.dial, target, s.phase === "working" ? 3 : 6, dt);
    if (dial.current) dial.current.rotation.z = -s.dial + rattle;
    if (wheel.current) wheel.current.rotation.z = -TAU * ease(range(p, 0.1, 0.5)) - rattle * 1.4;

    bolts.current.forEach((b, i) => {
      const start = 0.12 + i * 0.03;
      if (b) b.position.x = lerp(R - 0.1, R - 0.55, ease(range(p, start, start + 0.18)));
    });
    if (pivot.current) pivot.current.rotation.y = SWING * ease(range(p, 0.5, 1));

    // status panel: one lamp lit at a time
    const lit = s.phase === "open" ? 2 : s.phase === "working" ? 1 : 0;
    const flash = s.phase === "wrong" ? (Math.sin(s.phaseT * 22) > 0 ? 1 : 0.2) * Math.exp(-s.phaseT * 0.9) + 0.5 : 1;
    const pulse = s.phase === "working" ? 0.75 + 0.25 * Math.sin(s.t * 8) : 1;
    m.lamps.forEach((l, i) => { l.emissiveIntensity = damp(l.emissiveIntensity, i === lit ? 1.25 * flash * pulse : 0.05, 14, dt); });

    // camera: pointer parallax on the whole rig; after the door opens, move in and to the side
    const g = group.current;
    if (g) {
      g.rotation.y = damp(g.rotation.y, state.pointer.x * 0.1, 3, dt);
      g.rotation.x = damp(g.rotation.x, -state.pointer.y * 0.05, 3, dt);
      g.position.x = rattle * 0.5;
      g.position.y = 0.75;   // door sits a little high, leaving room for the password field below
    }
    // camera: distance fitted to the window so the whole door and panel are always in view; after the door has swung
    // open it moves in along the tunnel toward the room
    const cam = state.camera as THREE.PerspectiveCamera;
    const tan = Math.tan(THREE.MathUtils.degToRad(cam.fov / 2));
    const fitZ = Math.max(FIT_HALF_H / tan, FIT_HALF_W / (tan * (state.size.width / Math.max(1, state.size.height))));
    const shift = ease(range(p, 0.45, 0.9)), push = ease(range(p, 0.72, 1)), center = ease(range(p, 0.84, 1));
    const camX = 1.6 * shift * (1 - center);   // stay clear of the swung-out door, then line up with the opening
    cam.position.set(camX, 0.1 * shift, lerp(fitZ, 2.4, push));
    cam.lookAt(camX * 0.4, lerp(0, -0.2, push), lerp(0, ROOM_Z, push));
  });

  return (
    <>
      <Environment />
      <ambientLight intensity={0.25} />
      <spotLight position={[-4, 5, 7]} angle={0.7} penumbra={0.8} intensity={120} color="#fff1da" />
      <pointLight position={[5, -2, 5]} intensity={18} color="#7aa2ff" />
      <group ref={group}>
        <Wall m={m} />
        <VaultChamber radius={R + GAP} progress={live} />
        <group ref={pivot} position={[-HINGE_X, 0, 0]}>
          <group position={[HINGE_X, 0, 0]}>
            <DoorBody m={m} boltRefs={bolts} />
            <Wheel m={m} wheelRef={wheel} />
            <Dial m={m} dialRef={dial} />
          </group>
        </group>
        {[1.2, -1.2].map((y) => <mesh key={y} material={m.steel} position={[-HINGE_X, y, 0.05]}><cylinderGeometry args={[0.13, 0.13, 0.75, 20]} /></mesh>)}
      </group>
    </>
  );
}

export function VaultDoor({ phase, ticks = 0, initialOpen = false, onOpened, className = "" }: {
  phase: DoorPhase; ticks?: number; initialOpen?: boolean; onOpened?: () => void; className?: string;
}) {
  return (
    <Canvas className={className} dpr={[1, 1.75]} camera={{ position: [0, 0, 12], fov: 35, near: 0.1, far: 60 }} gl={{ antialias: true, alpha: true }}>
      <VaultScene phase={phase} ticks={ticks} initialOpen={initialOpen} onOpened={onOpened} />
    </Canvas>
  );
}
