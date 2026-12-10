"use client";
import { motion } from "framer-motion";
import Link from "next/link";
import { useState } from "react";
import { useToast } from "@/lib/toast";
import { useProfile } from "./AuthGate";
import { Confirm } from "./Confirm";
import { WebShowcase } from "./WebShowcase";

export function TopBar() {
  const { profile, lockNow, profiles, addProfile, switchTo, removeProfile } = useProfile();
  const toast = useToast();
  const [open, setOpen] = useState(false);
  const [removing, setRemoving] = useState<string | null>(null);
  const item = "block w-full cursor-pointer rounded-lg px-3 py-2 text-left text-[13px] hover:bg-white/10";
  return (
    <motion.header initial={{ y: -24, opacity: 0 }} animate={{ y: 0, opacity: 1 }} transition={{ duration: 0.4 }}
      className="absolute inset-x-0 top-0 z-20 flex h-[var(--top-h)] items-center gap-4 px-[var(--gutter)]">
      <Link href="/" className="hero-text text-[20px] font-bold tracking-[0.34em] text-ink">NOVA</Link>
      <div className="relative" onKeyDown={(e) => e.key === "Escape" && setOpen(false)}>
        <button className="cursor-pointer rounded-full hero-text px-3 py-1.5 text-[13px] font-medium text-white/90 hover:bg-white/10 hover:text-ink" aria-haspopup="menu" aria-expanded={open} onClick={() => setOpen((o) => !o)}>{profile?.name} ▾</button>
        {open && (
          <div role="menu" className="glass absolute left-0 top-full z-30 mt-1 w-56 rounded-2xl bg-black/60 p-1.5">
            {profiles.map((p) => (
              <div key={p.name} className="flex items-center">
                <button role="menuitem" className={`${item} flex-1 ${p.name === profile?.name ? "font-semibold text-ink" : "text-muted"}`}
                  onClick={() => { setOpen(false); if (p.name !== profile?.name) switchTo(p.name).catch(toast); }}>{p.name === profile?.name ? "✓ " : ""}{p.name}{p.lock ? " 🔒" : ""}</button>
                {p.name !== profile?.name && <button aria-label={`Remove ${p.name}`} className="cursor-pointer rounded-lg px-2 py-2 text-[13px] text-muted hover:bg-white/10 hover:text-danger"
                  onClick={() => { setOpen(false); setRemoving(p.name); }}>✕</button>}
              </div>
            ))}
            <button role="menuitem" className={`${item} border-t border-white/10 text-ink`} onClick={() => { setOpen(false); addProfile(); }}>＋ Add profile</button>
          </div>
        )}
      </div>
      <span className="flex-1" />
      <WebShowcase />
      <Link href="/settings/?section=appearance" className="metal-lite rounded-full px-4 py-2 text-[13px]">Change background</Link>
      {profile?.lockEnabled && <button className="btn-anim cursor-pointer rounded-full px-4 py-2 text-[13px]" onClick={() => lockNow().catch(toast)}>Log out</button>}
      <Confirm open={removing !== null} title={`Remove ${removing ?? ""}?`} message="The profile is removed from this list. Notes, projects and workflows are shared, so they are kept." confirmText="Remove"
        onCancel={() => setRemoving(null)} onConfirm={() => { const n = removing; setRemoving(null); if (n) removeProfile(n).catch(toast); }} />
    </motion.header>
  );
}
