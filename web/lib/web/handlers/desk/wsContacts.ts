// Web-demo mock of the full Contacts engine (Google People shape): list/get/create/update/delete/merge, labels and label members.
import type { ContactFields, ContactFull, ContactLabel, ContactValue } from "@/lib/workspace";
import { fail, get, put, uid, type Handlers } from "../../store";

const KEY = "ws.contacts", LKEY = "ws.contactLabels";
const SEED: [string, string, string, string, string, string][] = [   // first, last, email, phone, org, title
  ["Aarav", "Menon", "aarav.menon@example.com", "+91 555 11201", "", ""], ["Arjun", "Rao", "arjun.rao@example.com", "+91 555 44872", "Lumen Labs", "Engineer"],
  ["Maya", "Krishnan", "maya@pixelhaus.design", "+91 555 33410", "Pixelhaus", "Designer"], ["Priya", "Nair", "priya.nair@example.com", "+91 555 55119", "", ""],
  ["Dev", "Patel", "dev@lumenlabs.io", "+91 555 20987", "Lumen Labs", "CTO"], ["Sana", "Iyer", "sana@lumenlabs.io", "", "Lumen Labs", "Product"],
  ["Rohan", "Gupta", "rohan.gupta@example.com", "+91 555 77325", "", ""], ["Mom", "", "mom@example.com", "+91 555 10002", "", ""],
  ["Dad", "", "dad@example.com", "+91 555 10001", "", ""], ["Ishita", "Verma", "ishita.verma@example.com", "", "", ""],
  ["Kabir", "Singh", "kabir@openvoice.org", "+91 555 18833", "OpenVoice", "Maintainer"], ["Neha", "Joshi", "neha.joshi@example.com", "+91 555 66541", "", ""],
  ["GitHub", "Support", "support@github.com", "", "GitHub", ""], ["Mr. Hegde", "", "landlord@example.com", "+91 555 77700", "", "Landlord"],
  ["Tanmay", "Bose", "tanmay.bose@example.com", "+91 555 12345", "", ""], ["Lena", "Fischer", "lena.fischer@berlin-ai.de", "", "Berlin AI", "Researcher"],
  ["Aarav", "Menon", "aarav.menon@example.com", "", "", ""],   // a deliberate duplicate to show the merge suggestion
];
const FAMILY = new Set(["Mom", "Dad"]), WORK = new Set(["Dev", "Sana", "Arjun", "Maya"]);
const val = (v: string, type = ""): ContactValue[] => (v ? [{ value: v, type }] : []);
const seed = (): ContactFull[] => SEED.map(([first, last, email, phone, org, title], i) => ({
  id: `people/c${i + 1}`, etag: "e", first, last, name: `${first} ${last}`.trim(), email, phone, photo: "", emails: val(email, "home"), phones: val(phone, "mobile"),
  websites: [], addresses: i === 1 ? [{ value: "12 MG Road, Bengaluru 560001", type: "work" }] : [], org, title, birthday: i === 3 ? "1996-03-14" : "", notes: i === 0 ? "Met at the Bengaluru Python meetup." : "",
  labels: [...(FAMILY.has(first) ? ["family"] : []), ...(WORK.has(first) ? ["work"] : [])], starred: FAMILY.has(first),
}));
const seedLabels = (): { id: string; name: string }[] => [{ id: "family", name: "Family" }, { id: "work", name: "Work" }];

const all = () => get<ContactFull[]>(KEY, seed);
const clean = (rows?: ContactValue[]) => (rows ?? []).map((r) => ({ value: (r.value ?? "").trim(), type: r.type ?? "" })).filter((r) => r.value);
/** Validate a form and build the contact it describes (mirrors core/ws_contacts.py). */
function build(base: ContactFull, f: ContactFields): ContactFull {
  const emails = clean(f.emails), phones = clean(f.phones), first = (f.first ?? "").trim(), last = (f.last ?? "").trim();
  if (emails.some((e) => !e.value.includes("@"))) throw fail("One of the email addresses isn't valid");
  if (f.birthday && !/^(\d{4}|-)-\d{2}-\d{2}$/.test(f.birthday)) throw fail("That birthday isn't valid");
  if (!(first || last || emails.length || phones.length || (f.org ?? "").trim())) throw fail("Give the contact a name, email or phone");
  const name = `${first} ${last}`.trim();
  return { ...base, first, last, name: name || emails[0]?.value || "", emails, phones, email: emails[0]?.value ?? "", phone: phones[0]?.value ?? "", websites: clean(f.websites), addresses: clean(f.addresses),
    org: (f.org ?? "").trim(), title: (f.title ?? "").trim(), birthday: f.birthday ?? "", notes: (f.notes ?? "").trim() };
}
const find = (id: string) => { const c = all().find((x) => x.id === id || x.id === `people/${id}`); if (!c) throw fail("That contact no longer exists."); return c; };
const save = (rows: ContactFull[]) => put(KEY, rows);

export const handlers: Handlers = {
  "contacts.list": (p: { provider?: string; query?: string; label?: string }) => {
    if (p.provider === "microsoft") return [];
    const q = (p.query ?? "").trim().toLowerCase();
    return all().filter((c) => (!p.label || c.labels.includes(p.label) || (p.label === "starred" && c.starred))
      && (!q || [c.name, c.org, ...c.emails.map((e) => e.value), ...c.phones.map((x) => x.value)].join(" ").toLowerCase().includes(q)));
  },
  "contacts.get": (p: { id: string }) => find(p.id),
  "contacts.create": (p: { fields: ContactFields }) => {
    const c = build({ id: `people/c${uid()}`, etag: "e", name: "", email: "", phone: "", first: "", last: "", photo: "", emails: [], phones: [], websites: [], addresses: [], org: "", title: "", birthday: "", notes: "", labels: [], starred: false }, p.fields);
    save([...all(), c]); return c;
  },
  "contacts.update": (p: { id: string; fields: ContactFields }) => {
    const next = build(find(p.id), p.fields);
    save(all().map((c) => (c.id === next.id ? next : c))); return next;
  },
  "contacts.delete": (p: { id: string }) => { const c = find(p.id); save(all().filter((x) => x.id !== c.id)); return {}; },
  "contacts.merge": (p: { ids: string[] }) => {
    if (!Array.isArray(p.ids) || p.ids.length < 2) throw fail("Choose two or more different contacts to merge");
    const people = p.ids.map(find), [head] = people;
    const union = (k: "emails" | "phones" | "websites" | "addresses") => {
      const seen = new Set<string>(); return people.flatMap((c) => c[k]).filter((r) => { const key = r.value.toLowerCase(); return seen.has(key) ? false : (seen.add(key), true); });
    };
    const pick = (k: "first" | "last" | "org" | "title" | "birthday") => people.map((c) => c[k]).find(Boolean) ?? "";
    const merged = { ...build(head, { first: pick("first"), last: pick("last"), org: pick("org"), title: pick("title"), birthday: pick("birthday"), emails: union("emails"), phones: union("phones"),
      websites: union("websites"), addresses: union("addresses"), notes: [...new Set(people.map((c) => c.notes).filter(Boolean))].join("\n") }),
      labels: [...new Set(people.flatMap((c) => c.labels))], starred: people.some((c) => c.starred) };
    save(all().filter((c) => !p.ids.includes(c.id) || c.id === head.id).map((c) => (c.id === head.id ? merged : c))); return merged;
  },
  "contacts.labels": (p: { provider?: string }): ContactLabel[] => {
    if (p.provider === "microsoft") return [];
    const rows = all(), count = (id: string) => rows.filter((c) => c.labels.includes(id) || (id === "starred" && c.starred)).length;
    return [{ id: "starred", name: "Starred", system: true }, ...get(LKEY, seedLabels).map((l) => ({ ...l, system: false }))].map((l) => ({ ...l, count: count(l.id) }));
  },
  "contacts.labelCreate": (p: { name: string }) => {
    const name = (p.name ?? "").trim(); if (!name) throw fail("Give the label a name");
    const l = { id: `g${uid()}`, name }; put(LKEY, [...get(LKEY, seedLabels), l]); return { ...l, count: 0, system: false };
  },
  "contacts.labelRename": (p: { id: string; name: string }) => {
    const name = (p.name ?? "").trim(); if (!name) throw fail("Give the label a name");
    put(LKEY, get<{ id: string; name: string }[]>(LKEY, seedLabels).map((l) => (l.id === p.id ? { ...l, name } : l))); return {};
  },
  "contacts.labelDelete": (p: { id: string }) => {
    put(LKEY, get<{ id: string; name: string }[]>(LKEY, seedLabels).filter((l) => l.id !== p.id));
    save(all().map((c) => ({ ...c, labels: c.labels.filter((x) => x !== p.id) }))); return {};
  },
  "contacts.labelMembers": (p: { id: string; add?: string[]; remove?: string[] }) => {
    const add = new Set(p.add ?? []), rem = new Set(p.remove ?? []);
    if (!add.size && !rem.size) throw fail("Choose contacts to add or remove");
    save(all().map((c) => {
      if (p.id === "starred") return add.has(c.id) ? { ...c, starred: true } : rem.has(c.id) ? { ...c, starred: false } : c;
      return add.has(c.id) ? { ...c, labels: [...new Set([...c.labels, p.id])] } : rem.has(c.id) ? { ...c, labels: c.labels.filter((x) => x !== p.id) } : c;
    })); return {};
  },
};
