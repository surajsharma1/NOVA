"use client";
import { useEffect } from "react";
import { api } from "@/lib/bridge";
import type { AppSettings } from "@/lib/types";

const TOKENS = ["bg", "surface", "raised", "line", "ink", "muted", "accent"] as const;

/** Applies the desktop's colour scheme to the UI's colour tokens (Settings → Appearance → Colours). Re-applied when the setting changes. */
export function applyTheme(source: AppSettings["theme_source"]) {
  const root = document.documentElement.style;
  TOKENS.forEach((t) => root.removeProperty(`--color-${t}`));
  if (source !== "system") return Promise.resolve();
  return api<Partial<Record<(typeof TOKENS)[number], string>>>("theme.system").then((c) => {
    TOKENS.forEach((t) => { if (c[t]) root.setProperty(`--color-${t}`, c[t]!); });
  }).catch(() => {});
}

export function ThemeSync() {
  useEffect(() => {
    api<AppSettings>("settings.getAll").then((s) => applyTheme(s.theme_source)).catch(() => {});
  }, []);
  return null;
}
