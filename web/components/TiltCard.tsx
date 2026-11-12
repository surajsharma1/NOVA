"use client";
import { motion, useMotionValue, useSpring, useTransform } from "framer-motion";
import type { ReactNode } from "react";

// Card that tilts toward the cursor in 3D and lifts slightly.
export function TiltCard({ children, className = "", onClick }: { children: ReactNode; className?: string; onClick?: () => void }) {
  const mx = useMotionValue(0), my = useMotionValue(0);
  const spring = { stiffness: 220, damping: 22 };
  const rx = useSpring(useTransform(my, [-0.5, 0.5], [7, -7]), spring);
  const ry = useSpring(useTransform(mx, [-0.5, 0.5], [-7, 7]), spring);
  return (
    <div style={{ perspective: 900 }} className={onClick ? "cursor-pointer" : ""} onClick={onClick}>
      <motion.div
        className={`glass rounded-card ${className}`}
        style={{ rotateX: rx, rotateY: ry, transformStyle: "preserve-3d" }}
        whileHover={{ y: -4, scale: 1.015 }}
        transition={{ duration: 0.15 }}
        onPointerMove={(e) => {
          const r = e.currentTarget.getBoundingClientRect();
          mx.set((e.clientX - r.left) / r.width - 0.5);
          my.set((e.clientY - r.top) / r.height - 0.5);
        }}
        onPointerLeave={() => { mx.set(0); my.set(0); }}
      >
        {children}
      </motion.div>
    </div>
  );
}
