import type { ContactFields, ContactFull, ContactValue } from "@/lib/workspace";

const esc = (s: string) => s.replace(/\\/g, "\\\\").replace(/\n/g, "\\n").replace(/[,;]/g, (m) => `\\${m}`);
const unesc = (s: string) => s.replace(/\\([nN,;\\])/g, (_, c: string) => (c === "n" || c === "N" ? "\n" : c));
const line = (k: string, v: string) => `${k}:${v}`;
const typed = (k: string, type: string, v: string) => `${k}${type ? `;TYPE=${type.replace(/[^A-Za-z0-9-]/g, "")}` : ""}:${v}`;

/** vCard 3.0 text for the given contacts. */
export function toVcf(rows: ContactFull[]): string {
  return rows.map((c) => [
    "BEGIN:VCARD", "VERSION:3.0", line("N", `${esc(c.last)};${esc(c.first)};;;`), line("FN", esc(c.name || c.email || c.phone)),
    ...(c.org || c.title ? [line("ORG", esc(c.org)), ...(c.title ? [line("TITLE", esc(c.title))] : [])] : []),
    ...c.emails.map((e) => typed("EMAIL", e.type, esc(e.value))), ...c.phones.map((p) => typed("TEL", p.type, esc(p.value))),
    ...c.addresses.map((a) => typed("ADR", a.type, `;;${esc(a.value)};;;;`)), ...c.websites.map((w) => line("URL", esc(w.value))),
    ...(c.birthday ? [line("BDAY", c.birthday)] : []), ...(c.notes ? [line("NOTE", esc(c.notes))] : []), "END:VCARD",
  ].join("\r\n")).join("\r\n") + "\r\n";
}

const splitUnescaped = (s: string, sep: string) => s.split(new RegExp(`(?<!\\\\)${sep}`));

/** Contacts from vCard text (2.1/3.0/4.0, the common fields only). Cards with nothing usable are skipped. */
export function parseVcf(text: string): ContactFields[] {
  const lines = text.replace(/\r\n?/g, "\n").replace(/\n[ \t]/g, "").split("\n");
  const out: ContactFields[] = [];
  let cur: { f: ContactFields; emails: ContactValue[]; phones: ContactValue[]; websites: ContactValue[]; addresses: ContactValue[] } | null = null;
  for (const raw of lines) {
    const l = raw.trim();
    if (/^BEGIN:VCARD$/i.test(l)) { cur = { f: {}, emails: [], phones: [], websites: [], addresses: [] }; continue; }
    if (/^END:VCARD$/i.test(l) && cur) {
      const f = { ...cur.f, emails: cur.emails, phones: cur.phones, websites: cur.websites, addresses: cur.addresses };
      if (f.first || f.last || f.org || f.emails.length || f.phones.length) out.push(f);
      cur = null; continue;
    }
    const i = l.indexOf(":");
    if (!cur || i < 1) continue;
    const [name, ...params] = l.slice(0, i).split(";"), val = l.slice(i + 1), key = name.split(".").pop()!.toUpperCase();
    const type = (params.find((p) => /^TYPE=/i.test(p))?.slice(5) ?? params.find((p) => !p.includes("="))?? "").toLowerCase().split(",")[0];
    if (key === "N") { const [last = "", first = ""] = splitUnescaped(val, ";"); cur.f = { ...cur.f, last: unesc(last), first: unesc(first) }; }
    else if (key === "FN" && !cur.f.first && !cur.f.last) { const [first, ...rest] = unesc(val).split(" "); cur.f = { ...cur.f, first, last: rest.join(" ") }; }
    else if (key === "ORG") cur.f = { ...cur.f, org: unesc(splitUnescaped(val, ";")[0]) };
    else if (key === "TITLE") cur.f = { ...cur.f, title: unesc(val) };
    else if (key === "NOTE") cur.f = { ...cur.f, notes: unesc(val) };
    else if (key === "BDAY") { const d = val.replace(/-/g, ""); if (/^\d{8}$/.test(d)) cur.f = { ...cur.f, birthday: `${d.slice(0, 4)}-${d.slice(4, 6)}-${d.slice(6)}` }; }
    else if (key === "EMAIL") cur.emails.push({ value: unesc(val), type });
    else if (key === "TEL") cur.phones.push({ value: unesc(val), type });
    else if (key === "URL") cur.websites.push({ value: unesc(val), type: "" });
    else if (key === "ADR") cur.addresses.push({ value: splitUnescaped(val, ";").map(unesc).filter(Boolean).join(", "), type });
  }
  return out;
}
