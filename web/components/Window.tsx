"use client";
import { motion } from "framer-motion";
import { useRouter } from "next/navigation";
import type { ReactNode } from "react";
import { APPS } from "./Dock";

/** Every app except Home opens as a window over the dashboard, like launching an app from a dock. */
export function Window({ path, children }: { path: string; children: ReactNode }) {
  const router = useRouter();
  const app = APPS.find((a) => a.href !== "/" && path.startsWith(a.href));
  return (
    <motion.section key={path} initial={{ opacity: 0, scale: 0.97, y: 16 }} animate={{ opacity: 1, scale: 1, y: 0 }}
      transition={{ type: "spring", stiffness: 260, damping: 28 }}
      className="glass window absolute inset-x-[var(--gutter)] bottom-0 top-0 mx-auto flex max-w-[1800px] flex-col overflow-hidden rounded-[24px]">
      <div className="flex h-12 shrink-0 items-center px-[var(--gutter)]">
        <span className="text-[14px] font-semibold tracking-wide text-ink/90">{app?.label ?? ""}</span>
        <span className="flex-1" />
        <button onClick={() => router.push("/")} aria-label="Close window" title="Close"
          className="metal-lite grid h-8 w-8 cursor-pointer place-items-center rounded-full text-[13px]">✕</button>
      </div>
      <div className="window-body min-h-0 flex-1">{children}</div>
    </motion.section>
  );
}
