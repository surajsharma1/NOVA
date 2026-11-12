"use client";
import { motion } from "framer-motion";
import Link from "next/link";
import { useToast } from "@/lib/toast";
import { useProfile } from "./AuthGate";
import { GetStartedButton } from "./threeui/GetStartedButton";

/** The authored liquid-chrome button is drawn on a 540px stage; this crops the middle of it down to a toolbar size. */
function Crop({ w, h, scale, children }: { w: number; h: number; scale: number; children: React.ReactNode }) {
  return (
    <div className="relative overflow-hidden rounded-xl" style={{ width: w, height: h }}>
      <div className="absolute left-1/2 top-1/2 h-[540px] w-[540px]" style={{ transform: `translate(-50%,-50%) scale(${scale})` }}>{children}</div>
    </div>
  );
}

export function TopBar() {
  const { profile, lockNow } = useProfile();
  const toast = useToast();
  return (
    <motion.header initial={{ y: -24, opacity: 0 }} animate={{ y: 0, opacity: 1 }} transition={{ duration: 0.4 }}
      className="absolute inset-x-0 top-0 z-20 flex h-[var(--top-h)] items-center gap-4 px-6">
      <Link href="/" className="text-[20px] font-bold tracking-[0.34em] text-ink">NOVA</Link>
      <span className="text-[13px] text-muted">{profile?.name}</span>
      <span className="flex-1" />
      <Link href="/settings/?section=appearance" className="metal-lite rounded-full px-4 py-2 text-[13px]">Change background</Link>
      {profile?.lockEnabled && (
        <span className="relative">
          <Crop w={132} h={46} scale={0.34}><GetStartedButton label="Log out" onActivate={() => setTimeout(() => lockNow().catch(toast), 650)} /></Crop>
          <button className="sr-only" onClick={() => lockNow().catch(toast)}>Log out</button>
        </span>
      )}
    </motion.header>
  );
}
