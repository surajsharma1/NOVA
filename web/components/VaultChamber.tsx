"use client";
// What is behind the vault door: a ribbed steel tunnel through the wall, then a vault room whose walls are covered in
// safe-deposit boxes, with gold bars on the floor. It is dark while the door is shut and lights up as the door opens.
import { useFrame } from "@react-three/fiber";
import { useLayoutEffect, useMemo, useRef } from "react";
import * as THREE from "three";

const W = 9, H = 6;                 // room width / height
const Z0 = -3.55, Z1 = -11.5;       // room starts where the tunnel ends, back wall at Z1
const CELL_W = 0.9, CELL_H = 0.62;  // one deposit box
const COLORS = { box: "#3b4149", room: "#1a1d22", gold: "#d9a521", brass: "#b8934d", warm: "#ffc880", strip: "#fff0cf" };

const ease = (x: number) => x * x * (3 - 2 * x);
const range = (p: number, a: number, b: number) => Math.min(1, Math.max(0, (p - a) / (b - a)));

type Cell = { pos: [number, number, number]; rotY: number };

/** Positions of every deposit box: the back wall and both side walls. */
function boxCells(): Cell[] {
  const cells: Cell[] = [];
  const rows = Math.floor(H / CELL_H), cols = Math.floor(W / CELL_W), deep = Math.floor((Z0 - Z1) / CELL_W);
  const y = (r: number) => (r - (rows - 1) / 2) * CELL_H;
  for (let r = 0; r < rows; r++) {
    for (let c = 0; c < cols; c++) cells.push({ pos: [(c - (cols - 1) / 2) * CELL_W, y(r), Z1 + 0.06], rotY: 0 });
    for (let d = 0; d < deep; d++) {
      const z = Z0 - CELL_W * (d + 0.5);
      cells.push({ pos: [-W / 2 + 0.06, y(r), z], rotY: Math.PI / 2 }, { pos: [W / 2 - 0.06, y(r), z], rotY: -Math.PI / 2 });
    }
  }
  return cells;
}

function DepositBoxes() {
  const boxes = useRef<THREE.InstancedMesh>(null);
  const handles = useRef<THREE.InstancedMesh>(null);
  const cells = useMemo(boxCells, []);
  useLayoutEffect(() => {
    const b = boxes.current, h = handles.current;
    if (!b || !h) return;
    const d = new THREE.Object3D(), c = new THREE.Color();
    cells.forEach((cell, i) => {
      d.position.set(...cell.pos); d.rotation.set(0, cell.rotY, 0); d.scale.set(1, 1, 1); d.updateMatrix();
      b.setMatrixAt(i, d.matrix);
      b.setColorAt(i, c.setScalar(0.62 + ((i * 37) % 11) / 30));   // slight variation so the wall is not flat
      d.translateZ(0.09); d.updateMatrix();
      h.setMatrixAt(i, d.matrix);
    });
    b.instanceMatrix.needsUpdate = h.instanceMatrix.needsUpdate = true;
    if (b.instanceColor) b.instanceColor.needsUpdate = true;
  }, [cells]);
  return (
    <>
      <instancedMesh ref={boxes} args={[undefined, undefined, cells.length]}>
        <boxGeometry args={[CELL_W - 0.07, CELL_H - 0.07, 0.12]} />
        <meshStandardMaterial color={COLORS.box} metalness={0.85} roughness={0.42} />
      </instancedMesh>
      <instancedMesh ref={handles} args={[undefined, undefined, cells.length]}>
        <boxGeometry args={[0.26, 0.045, 0.05]} />
        <meshStandardMaterial color={COLORS.brass} metalness={1} roughness={0.25} />
      </instancedMesh>
    </>
  );
}

/** A pyramid of gold bars (rows of 5, 4, 3, 2, 1). */
function GoldStack({ position, scale = 1 }: { position: [number, number, number]; scale?: number }) {
  const bars = useMemo(() => {
    const out: [number, number][] = [];
    for (let row = 0; row < 5; row++) for (let i = 0; i < 5 - row; i++) out.push([(i - (4 - row) / 2) * 0.62, row * 0.2]);
    return out;
  }, []);
  return (
    <group position={position} scale={scale}>
      {bars.map(([x, y]) => (
        <mesh key={`${x}${y}`} position={[x, y + 0.1, 0]}>
          <boxGeometry args={[0.58, 0.18, 0.3]} />
          <meshStandardMaterial color={COLORS.gold} metalness={1} roughness={0.22} />
        </mesh>
      ))}
    </group>
  );
}

function glowTexture() {
  const c = document.createElement("canvas");
  c.width = c.height = 128;
  const g = c.getContext("2d")!;
  const grad = g.createRadialGradient(64, 64, 0, 64, 64, 64);
  grad.addColorStop(0, "rgba(255,214,150,0.9)");
  grad.addColorStop(0.55, "rgba(255,170,80,0.35)");
  grad.addColorStop(1, "rgba(255,150,60,0)");
  g.fillStyle = grad;
  g.fillRect(0, 0, 128, 128);
  return new THREE.CanvasTexture(c);
}

export function VaultChamber({ radius, progress }: { radius: number; progress: { current: { p: number } } }) {
  const lights = useRef<(THREE.PointLight | null)[]>([]);
  const stripMat = useRef<THREE.MeshStandardMaterial>(null);
  const glow = useRef<THREE.MeshBasicMaterial>(null);
  const tex = useMemo(glowTexture, []);
  const roomZ = (Z0 + Z1) / 2, depth = Z0 - Z1;

  useFrame(() => {
    const level = ease(range(progress.current.p, 0.4, 0.85));
    lights.current[0] && (lights.current[0].intensity = 12 * level);
    lights.current[1] && (lights.current[1].intensity = 9 * level);
    if (stripMat.current) stripMat.current.emissiveIntensity = 1.4 * level;
    if (glow.current) glow.current.opacity = 0.4 * level;
  });

  return (
    <group>
      {/* tunnel through the wall: steel lining with ribs */}
      <mesh position={[0, 0, -2.05]} rotation={[Math.PI / 2, 0, 0]}>
        <cylinderGeometry args={[radius, radius, 3, 72, 1, true]} />
        <meshStandardMaterial color="#14161a" metalness={0.6} roughness={0.6} side={THREE.BackSide} />
      </mesh>
      {[-0.9, -1.6, -2.3, -3.0].map((z) => (
        <mesh key={z} position={[0, 0, z]}><torusGeometry args={[radius - 0.02, 0.06, 12, 72]} /><meshStandardMaterial color={COLORS.box} metalness={0.9} roughness={0.35} /></mesh>
      ))}
      {/* warm haze across the opening, visible once the door has swung away */}
      <mesh position={[0, 0, -0.2]}>
        <circleGeometry args={[radius - 0.05, 48]} />
        <meshBasicMaterial ref={glow} map={tex} transparent opacity={0} blending={THREE.AdditiveBlending} depthWrite={false} />
      </mesh>

      {/* the room */}
      <mesh position={[0, -H / 2, roomZ]} rotation={[-Math.PI / 2, 0, 0]}><planeGeometry args={[W, depth]} /><meshStandardMaterial color={COLORS.room} metalness={0.7} roughness={0.3} /></mesh>
      <mesh position={[0, H / 2, roomZ]} rotation={[Math.PI / 2, 0, 0]}><planeGeometry args={[W, depth]} /><meshStandardMaterial color={COLORS.room} metalness={0.7} roughness={0.5} /></mesh>
      <DepositBoxes />
      {[-5.5, -8, -10.5].map((z) => (
        <mesh key={z} position={[0, H / 2 - 0.06, z]}>
          <boxGeometry args={[W * 0.45, 0.05, 0.28]} />
          <meshStandardMaterial ref={z === -5.5 ? stripMat : undefined} color="#222" emissive={COLORS.strip} emissiveIntensity={0} />
        </mesh>
      ))}
      <GoldStack position={[-1.4, -H / 2, -6.2]} />
      <GoldStack position={[1.7, -H / 2, -8]} scale={1.25} />
      <pointLight ref={(l) => { lights.current[0] = l; }} position={[0, 2.2, -5.5]} color={COLORS.warm} intensity={0} distance={22} decay={1.3} />
      <pointLight ref={(l) => { lights.current[1] = l; }} position={[0, 1.5, -9.5]} color={COLORS.warm} intensity={0} distance={22} decay={1.3} />
    </group>
  );
}

