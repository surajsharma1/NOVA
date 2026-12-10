import type { ContactFields, ContactFull } from "@/lib/workspace";

export const label = (c: ContactFull) => c.name || c.email || c.phone || "(no name)";
export const hue = (s: string) => { let h = 0; for (const ch of s) h = (h * 31 + ch.charCodeAt(0)) % 360; return h; };
export const initials = (c: ContactFull) => {
  const parts = label(c).split(/\s+/).filter(Boolean);
  return ((parts[0]?.[0] ?? "?") + (parts.length > 1 ? parts[parts.length - 1][0] : "")).toUpperCase();
};
export const letterOf = (c: ContactFull) => { const ch = label(c)[0]?.toUpperCase() ?? "#"; return /[A-Z]/.test(ch) ? ch : "#"; };
export const LETTERS = [..."ABCDEFGHIJKLMNOPQRSTUVWXYZ", "#"];

/** Group contacts (already sorted by name) under their first letter. */
export function groupByLetter(rows: ContactFull[]): [string, ContactFull[]][] {
  const m = new Map<string, ContactFull[]>();
  [...rows].sort((a, b) => label(a).localeCompare(label(b))).forEach((c) => m.set(letterOf(c), [...(m.get(letterOf(c)) ?? []), c]));
  return [...m.entries()].sort(([a], [b]) => (a === "#" ? 1 : b === "#" ? -1 : a.localeCompare(b)));
}

const digits = (s: string) => s.replace(/\D/g, "");
/** Sets of 2+ contacts that share an email, a phone number (7+ digits) or the same full name. */
export function findDuplicates(rows: ContactFull[]): ContactFull[][] {
  const parent = new Map<string, string>(rows.map((c) => [c.id, c.id]));
  const root = (x: string): string => (parent.get(x) === x ? x : root(parent.get(x)!));
  const seen = new Map<string, string>();
  for (const c of rows) {
    const keys = [...c.emails.map((e) => `e:${e.value.toLowerCase()}`), ...c.phones.map((p) => digits(p.value)).filter((d) => d.length >= 7).map((d) => `p:${d.slice(-10)}`),
      ...(c.name.trim() ? [`n:${c.name.trim().toLowerCase()}`] : [])];
    for (const k of keys) { const o = seen.get(k); if (o) parent.set(root(c.id), root(o)); else seen.set(k, c.id); }
  }
  const groups = new Map<string, ContactFull[]>();
  rows.forEach((c) => groups.set(root(c.id), [...(groups.get(root(c.id)) ?? []), c]));
  return [...groups.values()].filter((g) => g.length > 1);
}

export const toFields = (c: ContactFull): ContactFields => ({
  first: c.first, last: c.last, org: c.org, title: c.title, birthday: c.birthday, notes: c.notes, etag: c.etag,
  emails: c.emails, phones: c.phones, websites: c.websites, addresses: c.addresses,
});
