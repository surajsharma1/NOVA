"use client";
import { motion } from "framer-motion";
import type { ReactNode } from "react";

// Re-mounts per route: 200 ms page transition.
export default function Template({ children }: { children: ReactNode }) {
  return (
    <motion.div initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.2 }} className="h-full">
      {children}
    </motion.div>
  );
}
