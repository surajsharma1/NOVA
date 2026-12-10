import type { MailRow } from "@/lib/types";

export const when = (iso: string): string => {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "";
  const now = new Date();
  if (now.toDateString() === d.toDateString()) return d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
  return d.toLocaleDateString([], now.getFullYear() === d.getFullYear() ? { day: "numeric", month: "short" } : { day: "numeric", month: "short", year: "numeric" });
};

export const fullDate = (iso: string): string => {
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? "" : d.toLocaleString([], { dateStyle: "medium", timeStyle: "short" });
};

export const sizeText = (n: number): string => (n > 1048576 ? `${(n / 1048576).toFixed(1)} MB` : n > 1024 ? `${Math.round(n / 1024)} KB` : n ? `${n} B` : "");

/** "Ann Lee <ann@x.com>" -> "Ann Lee"; a bare address stays as is. */
export const nameOf = (from: string): string => from.replace(/<[^>]*>/g, "").replace(/"/g, "").trim() || from;
export const addrOf = (from: string): string => /<([^>]+)>/.exec(from)?.[1] ?? from.trim();
export const baseName = (path: string): string => path.split("/").filter(Boolean).pop() ?? path;

export const allIds = (rows: MailRow[]): string[] => rows.flatMap((r) => r.ids);

/** Labels shown as chips on a row: the user's own, never system ones. */
export const SYSTEM = new Set(["INBOX", "UNREAD", "STARRED", "IMPORTANT", "SENT", "DRAFT", "SPAM", "TRASH", "CHAT", "CATEGORY_PERSONAL", "CATEGORY_SOCIAL", "CATEGORY_PROMOTIONS", "CATEGORY_UPDATES", "CATEGORY_FORUMS"]);
