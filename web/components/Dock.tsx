"use client";
import { motion } from "framer-motion";
import Link from "next/link";
import { usePathname } from "next/navigation";
import type { ReactNode } from "react";

const I = (d: ReactNode) => (
  <svg viewBox="0 0 24 24" className="h-[26px] w-[26px]" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden>{d}</svg>
);

export const APPS: { href: string; label: string; icon: ReactNode }[] = [
  { href: "/", label: "Home", icon: I(<><path d="M3 11l9-7 9 7" /><path d="M5 10v10h5v-6h4v6h5V10" /></>) },
  { href: "/notes/", label: "Notes", icon: I(<><path d="M6 3h9l4 4v14H6z" /><path d="M14 3v5h5M9 13h7M9 17h5" /></>) },
  { href: "/projects/", label: "Projects", icon: I(<><path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z" /></>) },
  { href: "/docker/", label: "Docker", icon: I(<><rect x="3" y="11" width="4" height="3" /><rect x="8" y="11" width="4" height="3" /><rect x="13" y="11" width="4" height="3" /><rect x="8" y="7" width="4" height="3" /><path d="M2 15c1 4 5 6 10 6 6 0 9-3 10-8-1 0-2-.3-3-1" /></>) },
  { href: "/workflows/", label: "Workflows", icon: I(<><circle cx="6" cy="6" r="2.5" /><circle cx="18" cy="12" r="2.5" /><circle cx="6" cy="18" r="2.5" /><path d="M8.5 6H12a3 3 0 0 1 3 3v.5M8.5 18H12a3 3 0 0 0 3-3v-.5" /></>) },
  { href: "/webapps/", label: "Web Apps", icon: I(<><circle cx="12" cy="12" r="9" /><path d="M3 12h18M12 3c2.6 2.8 4 5.8 4 9s-1.4 6.2-4 9c-2.6-2.8-4-5.8-4-9s1.4-6.2 4-9z" /></>) },
  { href: "/meeting/", label: "Meeting", icon: I(<><rect x="3" y="6" width="13" height="12" rx="2" /><path d="M16 10l5-3v10l-5-3" /></>) },
  { href: "/music/", label: "Music", icon: I(<><path d="M9 18V5l11-2v13" /><circle cx="6.5" cy="18" r="2.5" /><circle cx="17.5" cy="16" r="2.5" /></>) },
  { href: "/storage/", label: "Storage", icon: I(<><ellipse cx="12" cy="6" rx="8" ry="3" /><path d="M4 6v6c0 1.7 3.6 3 8 3s8-1.3 8-3V6M4 12v6c0 1.7 3.6 3 8 3s8-1.3 8-3v-6" /></>) },
  { href: "/assistant/", label: "Assistant", icon: I(<><path d="M12 3l1.9 5.1L19 10l-5.1 1.9L12 17l-1.9-5.1L5 10l5.1-1.9z" /><path d="M19 16l.8 2.2L22 19l-2.2.8L19 22l-.8-2.2L16 19l2.2-.8z" /></>) },
  { href: "/settings/", label: "Settings", icon: I(<><circle cx="12" cy="12" r="3" /><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z" /></>) },
];

export function Dock() {
  const path = usePathname();
  const active = (h: string) => (h === "/" ? path === "/" : path.startsWith(h));
  return (
    <motion.nav initial={{ y: 80, opacity: 0 }} animate={{ y: 0, opacity: 1 }} transition={{ type: "spring", stiffness: 220, damping: 26, delay: 0.1 }}
      className="glass absolute inset-x-0 bottom-4 z-20 mx-auto flex w-max max-w-[calc(100%-24px)] items-end gap-1.5 rounded-[26px] px-3 pb-2.5 pt-3" aria-label="Apps">
      {APPS.map((a) => (
        <Link key={a.href} href={a.href} className="group relative flex w-[62px] flex-col items-center gap-1 outline-none">
          <motion.span whileHover={{ y: -8, scale: 1.16 }} whileTap={{ scale: 0.94 }} transition={{ type: "spring", stiffness: 420, damping: 22 }}
            className={`dock-tile grid h-[52px] w-[52px] place-items-center rounded-2xl border transition-colors duration-150 group-focus-visible:ring-2 group-focus-visible:ring-white/70 ${
              active(a.href) ? "border-accent/60 bg-accent/25 text-white" : "border-white/10 bg-white/[0.06] text-ink/85 group-hover:bg-white/[0.12]"}`}>
            {a.icon}
          </motion.span>
          <span className={`dock-label text-[11px] leading-none ${active(a.href) ? "font-semibold text-ink" : "text-muted group-hover:text-ink"}`}>{a.label}</span>
          <span className={`absolute -bottom-1.5 h-1 w-1 rounded-full bg-accent transition-opacity ${active(a.href) ? "opacity-100" : "opacity-0"}`} />
        </Link>
      ))}
    </motion.nav>
  );
}
