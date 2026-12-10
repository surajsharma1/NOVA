// Mail: a connected Google-style mailbox held in the browser. Search, threads, labels, drafts, send, archive, star and modify all work on persisted state.
import type { MailAccount, MailAction, MailDraft, MailLabel, MailMessage, MailPage, MailRow } from "@/lib/types";
import { desktopOnly, fail, get, put, uid, type Handlers } from "../../store";
import { ME, ME_ADDR, THREADS, USER_LABELS, type SeedThread } from "./mailSeed";

const MSGS = "desk.mail.msgs", DRAFTS = "desk.mail.drafts", LABELS = "desk.mail.labels", SIG = "desk.mail.signature", PAGE = 25, HOUR = 36e5;
type Rec = { m: MailMessage; ago?: number; t?: number };      // seeded mail stores "ago" (so it never goes stale); new mail stores an absolute time
type DraftRec = { draftId: string; messageId: string; t: number; draft: MailDraft };

const FOLDERS: [string, string][] = [["INBOX", "Inbox"], ["STARRED", "Starred"], ["IMPORTANT", "Important"], ["SENT", "Sent"], ["DRAFT", "Drafts"], ["SPAM", "Spam"], ["TRASH", "Trash"], ["ALL", "All Mail"]];
const CATS: [string, string][] = [["CATEGORY_PERSONAL", "Primary"], ["CATEGORY_SOCIAL", "Social"], ["CATEGORY_PROMOTIONS", "Promotions"], ["CATEGORY_UPDATES", "Updates"], ["CATEGORY_FORUMS", "Forums"]];

const addrOf = (s: string) => /<([^>]+)>/.exec(s)?.[1] ?? s.trim();
const nameOf = (s: string) => s.replace(/<[^>]*>/g, "").replace(/"/g, "").trim() || s;
const plain = (t: string, n = 110) => t.replace(/\s+/g, " ").trim().slice(0, n);

// ---- seeding
function seed(): Rec[] {
  const out: Rec[] = [];
  THREADS.forEach((t: SeedThread, ti) => {
    const tid = `th${(ti + 1).toString(16).padStart(3, "0")}`;
    let prev = "";
    t.msgs.forEach((s, mi) => {
      const id = `${tid}m${mi}`, messageId = `<${id}@mail.gmail.com>`;
      const labels = s.me ? ["SENT"] : [...t.labels, ...(t.user ?? []), ...(s.unread ? ["UNREAD"] : []), ...(t.starred && mi === 0 ? ["STARRED"] : []), ...(t.important ? ["IMPORTANT"] : [])];
      const to = s.me ? (t.msgs.find((x) => !x.me) ? t.from : "lena.fischer@berlin-ai.de") : ME;
      out.push({ ago: s.h * HOUR, m: {
        id, threadId: tid, from: s.me ? ME : t.from, to: s.me && t.from === ME ? "Lena Fischer <lena.fischer@berlin-ai.de>" : to, cc: "", bcc: "", replyTo: "", subject: mi ? `Re: ${t.subj.replace(/^Re: /, "")}` : t.subj,
        snippet: plain(s.text), date: "", dateHeader: "", unread: !!s.unread, starred: labels.includes("STARRED"), important: labels.includes("IMPORTANT"), labels, messageId,
        inReplyTo: prev, references: prev, text: s.text, html: s.html ?? "", blockedImages: 0,
        attachments: (s.att ?? []).map(([filename, mimeType, size], i) => ({ id: `att${i}`, partId: String(i + 1), filename, mimeType, size, contentId: "", inline: false })), unsubscribe: { url: "", mailto: "" } } });
      prev = messageId;
    });
  });
  return out;
}
const recs = () => get<Rec[]>(MSGS, seed);
const save = (r: Rec[]) => put(MSGS, r);
const timeOf = (r: Rec) => r.t ?? Date.now() - (r.ago ?? 0);
const view = (r: Rec): MailMessage => ({ ...r.m, date: new Date(timeOf(r)).toISOString(), dateHeader: new Date(timeOf(r)).toUTCString() });
const userLabels = () => get<{ id: string; name: string; color: string }[]>(LABELS, () => USER_LABELS);

const withLabels = (m: MailMessage, add: string[], remove: string[]): MailMessage => {
  const labels = [...m.labels.filter((l) => !remove.includes(l)), ...add.filter((l) => !m.labels.includes(l))];
  return { ...m, labels, unread: labels.includes("UNREAD"), starred: labels.includes("STARRED"), important: labels.includes("IMPORTANT") };
};
const modifyIds = (ids: string[], add: string[], remove: string[]) => {
  const set = new Set(ids);
  save(recs().map((r) => (set.has(r.m.id) ? { ...r, m: withLabels(r.m, add, remove) } : r)));
  return null;
};

// ---- threads and rows
const byThread = (all: Rec[]) => {
  const map = new Map<string, Rec[]>();
  all.forEach((r) => map.set(r.m.threadId, [...(map.get(r.m.threadId) ?? []), r]));
  map.forEach((l) => l.sort((a, b) => timeOf(a) - timeOf(b)));
  return map;
};
function rowOf(list: Rec[]): MailRow {
  const first = view(list[0]), last = view(list[list.length - 1]);
  const names = [...new Set(list.map((r) => (r.m.from === ME ? "Me" : nameOf(r.m.from))))];
  const labels = [...new Set(list.flatMap((r) => r.m.labels))].sort();
  return { id: first.threadId, threadId: first.threadId, count: list.length, from: names.slice(-3).join(", "), subject: first.subject.replace(/^Re: /, ""), snippet: last.snippet, date: last.date,
    unread: labels.includes("UNREAD"), starred: labels.includes("STARRED"), important: labels.includes("IMPORTANT"), labels, ids: list.map((r) => r.m.id) };
}

type Pred = (list: Rec[]) => boolean;
const anyMsg = (f: (r: Rec) => boolean): Pred => (l) => l.some(f);
function tokenize(q: string): string[] { return [...q.matchAll(/(?:[^\s"]+:)?"[^"]*"|\S+/g)].map((m) => m[0].replace(/"/g, "")); }
function toPred(tok: string): Pred {
  const [k, ...rest] = tok.split(":"), v = rest.join(":").toLowerCase();
  const text = (r: Rec) => `${r.m.subject} ${r.m.text} ${r.m.from} ${r.m.to}`.toLowerCase();
  if (rest.length) {
    if (k === "from") return anyMsg((r) => r.m.from.toLowerCase().includes(v));
    if (k === "to") return anyMsg((r) => r.m.to.toLowerCase().includes(v));
    if (k === "subject") return anyMsg((r) => r.m.subject.toLowerCase().includes(v));
    if (k === "label" || k === "in") return anyMsg((r) => r.m.labels.some((l) => l.toLowerCase() === v || userLabels().find((u) => u.id === l)?.name.toLowerCase() === v));
    if (k === "is") return anyMsg((r) => (v === "unread" ? r.m.unread : v === "read" ? !r.m.unread : v === "starred" ? r.m.starred : v === "important" ? r.m.important : true));
    if (k === "has" && v.startsWith("attach")) return anyMsg((r) => r.m.attachments.length > 0);
    if (k === "after" || k === "before") { const t = new Date(v.replace(/\//g, "-")).getTime(); return anyMsg((r) => (k === "after" ? timeOf(r) >= t : timeOf(r) < t)); }
  }
  const needle = tok.toLowerCase();
  return anyMsg((r) => text(r).includes(needle));
}

function search(p: { provider?: string; label?: string; query?: string; page?: string }): MailPage {
  if (p.provider === "microsoft") return { threads: [], next: "", estimate: 0 };
  const label = p.label ?? "", preds = tokenize(p.query ?? "").map(toPred);
  const inLabel: Pred = label === "" || label === "ALL" ? (l) => l.some((r) => !r.m.labels.includes("TRASH") && !r.m.labels.includes("SPAM")) : (l) => l.some((r) => r.m.labels.includes(label));
  const rows = [...byThread(recs()).values()].filter((l) => inLabel(l) && preds.every((f) => f(l))).map(rowOf).sort((a, b) => b.date.localeCompare(a.date));
  const start = Number(p.page) || 0;
  return { threads: rows.slice(start, start + PAGE), next: start + PAGE < rows.length ? String(start + PAGE) : "", estimate: rows.length };
}

function counts(ids?: string[]) {
  const map = byThread(recs()), out: Record<string, { unread: number; total: number }> = {};
  const wanted = ids ?? [...FOLDERS.map(([i]) => i), ...CATS.map(([i]) => i), ...userLabels().map((l) => l.id)];
  const drafts = get<DraftRec[]>(DRAFTS, seedDrafts).length;
  wanted.forEach((id) => {
    if (id === "DRAFT") { out[id] = { unread: 0, total: drafts }; return; }
    const lists = [...map.values()].filter((l) => (id === "ALL" ? l.some((r) => !r.m.labels.some((x) => x === "TRASH" || x === "SPAM")) : l.some((r) => r.m.labels.includes(id))));
    out[id] = { unread: lists.filter((l) => l.some((r) => r.m.unread)).length, total: lists.length };
  });
  return out;
}

// ---- actions
const ACTIONS: Record<Exclude<MailAction, "delete">, [string[], string[]]> = {
  archive: [[], ["INBOX"]], unarchive: [["INBOX"], []], spam: [["SPAM"], ["INBOX"]], notSpam: [["INBOX"], ["SPAM"]], star: [["STARRED"], []], unstar: [[], ["STARRED"]],
  important: [["IMPORTANT"], []], read: [[], ["UNREAD"]], unread: [["UNREAD"], []], trash: [["TRASH"], ["INBOX"]], untrash: [[], ["TRASH"]],
};
function act(action: MailAction, ids: string[]) {
  if (action === "delete") { const set = new Set(ids); save(recs().filter((r) => !set.has(r.m.id))); return null; }
  const spec = ACTIONS[action];
  if (!spec) throw fail("Unknown action.");
  return modifyIds(ids, spec[0], spec[1]);
}

// ---- drafts and sending
const seedDrafts = (): DraftRec[] => [
  { draftId: "dr1", messageId: "drm1", t: Date.now() - 5 * HOUR, draft: { to: "sana@lumenlabs.io", cc: "", bcc: "", subject: "Vault encryption details", body: "Hi Sana,\n\nHere is how the vault derives its key:\n- ", threadId: "", inReplyTo: "", references: "", attachments: [], keep: [] } },
  { draftId: "dr2", messageId: "drm2", t: Date.now() - 30 * HOUR, draft: { to: "", cc: "", bcc: "", subject: "Release notes 1.0 (draft)", body: "Highlights:\n- Web demo\n- Provider fallback\n- Plugin API (preview)", threadId: "", inReplyTo: "", references: "", attachments: [], keep: [] } },
];
const drafts = () => get<DraftRec[]>(DRAFTS, seedDrafts);
const draftRow = (d: DraftRec): MailRow => ({ id: d.messageId, threadId: d.draft.threadId || d.messageId, count: 1, from: "Draft", subject: d.draft.subject || "(no subject)", snippet: plain(d.draft.body),
  date: new Date(d.t).toISOString(), unread: false, starred: false, important: false, labels: ["DRAFT"], ids: [d.messageId], isDraft: true, draftId: d.draftId });

function saveDraft(draft: MailDraft) {
  const list = drafts(), id = draft.draftId || `dr-${uid()}`, messageId = `drm-${uid()}`;
  const rec: DraftRec = { draftId: id, messageId, t: Date.now(), draft: { ...draft, draftId: id } };
  put(DRAFTS, list.some((d) => d.draftId === id) ? list.map((d) => (d.draftId === id ? rec : d)) : [rec, ...list]);
  return { draftId: id, id: messageId, threadId: draft.threadId || messageId };
}

function send(p: { draft?: MailDraft; to?: string; subject?: string; body?: string }) {
  const d: MailDraft = p.draft ?? { to: p.to ?? "", cc: "", bcc: "", subject: p.subject ?? "", body: p.body ?? "", threadId: "", inReplyTo: "", references: "", attachments: [], keep: [] };
  if (!d.to.trim()) throw fail("Add at least one recipient.");
  const id = `sent-${uid()}`, threadId = d.threadId || id;
  const rec: Rec = { t: Date.now(), m: { id, threadId, from: ME, to: d.to, cc: d.cc, bcc: d.bcc, replyTo: "", subject: d.subject || "(no subject)", snippet: plain(d.body), date: "", dateHeader: "", unread: false, starred: false, important: false,
    labels: ["SENT"], messageId: `<${id}@mail.gmail.com>`, inReplyTo: d.inReplyTo, references: d.references, text: d.body, html: "", blockedImages: 0,
    attachments: [...d.attachments.map((a, i) => ({ id: `a${i}`, partId: String(i + 1), filename: a.path.split("/").pop() ?? "file", mimeType: "application/octet-stream", size: 0, contentId: "", inline: false })), ...d.keep.map((k) => ({ id: k.attachmentId, partId: k.partId, filename: k.filename, mimeType: k.mimeType, size: k.size, contentId: "", inline: false }))],
    unsubscribe: { url: "", mailto: "" } } };
  save([...recs(), rec]);
  if (d.draftId) put(DRAFTS, drafts().filter((x) => x.draftId !== d.draftId));
  return { id, threadId };
}

function context(id: string, mode: "reply" | "reply_all" | "forward"): MailDraft {
  const r = recs().find((x) => x.m.id === id);
  if (!r) throw fail("That message is no longer here.");
  const m = view(r), when = new Date(m.date).toLocaleString([], { dateStyle: "medium", timeStyle: "short" });
  const quoted = m.text.split("\n").map((l) => `> ${l}`).join("\n");
  const base = { cc: "", bcc: "", threadId: m.threadId, inReplyTo: m.messageId, references: [m.references, m.messageId].filter(Boolean).join(" "), attachments: [], keep: [] };
  const subject = m.subject.replace(/^(re|fwd?): */i, "");
  if (mode === "forward") return { ...base, threadId: "", inReplyTo: "", references: "", to: "", subject: `Fwd: ${subject}`, body: `\n\n---------- Forwarded message ----------\nFrom: ${m.from}\nDate: ${when}\nSubject: ${m.subject}\nTo: ${m.to}\n\n${m.text}` };
  const others = mode === "reply_all" ? [m.to, m.cc].join(",").split(",").map((s) => s.trim()).filter((s) => s && !s.includes(ME_ADDR)).join(", ") : "";
  return { ...base, cc: others, to: addrOf(m.replyTo || m.from), subject: `Re: ${subject}`, body: `\n\nOn ${when}, ${m.from} wrote:\n${quoted}` };
}

const gone = (name: string) => { throw desktopOnly(name); };
const status = (): MailAccount[] => [
  { id: "google", name: "Google", configured: true, connected: true, email: ME_ADDR, needsSecret: true, needsReconnect: false },
  { id: "microsoft", name: "Microsoft", configured: true, connected: false, email: "", needsSecret: false, needsReconnect: false },
];
const labelList = (): MailLabel[] => [
  ...FOLDERS.map(([id, name]) => ({ id, name, kind: "folder" as const, color: "" })), ...CATS.map(([id, name]) => ({ id, name, kind: "category" as const, color: "" })),
  ...[...userLabels()].sort((a, b) => a.name.localeCompare(b.name)).map((l) => ({ id: l.id, name: l.name, kind: "label" as const, color: l.color })),
];

export const mailHandlers: Handlers = {
  "mail.status": () => status(),
  "mail.connect": () => gone("Signing in to your mail account"),
  "mail.disconnect": () => gone("Signing out of your mail account"),
  "mail.configure": () => gone("Registering an OAuth app"),
  "mail.labels": (p: { provider?: string }) => (p.provider === "microsoft" ? [{ id: "INBOX", name: "Inbox", kind: "folder", color: "" }] : labelList()),
  "mail.unreadCounts": (p: { ids?: string[] }) => counts(p.ids),
  "mail.search": (p) => search(p),
  "mail.drafts": (p: { provider?: string }) => {
    const list = p.provider === "microsoft" ? [] : drafts().sort((a, b) => b.t - a.t);
    return { threads: list.map(draftRow), next: "", estimate: list.length } satisfies MailPage;
  },
  "mail.thread": (p: { id: string }) => {
    const list = byThread(recs()).get(p.id);
    if (!list) throw fail("That conversation is no longer here.");
    return { id: p.id, subject: list[0].m.subject.replace(/^Re: /, ""), messages: list.map(view) };
  },
  "mail.get": (p: { id: string }) => { const r = recs().find((x) => x.m.id === p.id); if (!r) throw fail("That message is no longer here."); return view(r); },
  "mail.action": (p: { action: MailAction; ids: string[] }) => act(p.action, p.ids ?? []),
  "mail.modify": (p: { ids: string[]; add?: string[]; remove?: string[] }) => modifyIds(p.ids ?? [], p.add ?? [], p.remove ?? []),
  "mail.labelCreate": (p: { name: string }) => {
    const name = String(p.name ?? "").trim();
    if (!name) throw fail("Give the label a name.");
    if (userLabels().some((l) => l.name.toLowerCase() === name.toLowerCase())) throw fail("A label with that name already exists.");
    const l = { id: `Label_${uid()}`, name, color: "" };
    put(LABELS, [...userLabels(), l]);
    return { ...l, kind: "label" };
  },
  "mail.labelRename": (p: { id: string; name: string }) => {
    const name = String(p.name ?? "").trim();
    if (!name) throw fail("Give the label a name.");
    put(LABELS, userLabels().map((l) => (l.id === p.id ? { ...l, name } : l)));
    return { id: p.id, name, kind: "label", color: userLabels().find((l) => l.id === p.id)?.color ?? "" };
  },
  "mail.labelDelete": (p: { id: string }) => {
    put(LABELS, userLabels().filter((l) => l.id !== p.id));
    save(recs().map((r) => ({ ...r, m: withLabels(r.m, [], [p.id]) })));
    return null;
  },
  "mail.context": (p: { id: string; mode: "reply" | "reply_all" | "forward" }) => context(p.id, p.mode),
  "mail.send": (p) => send(p),
  "mail.draftSave": (p: { draft: MailDraft }) => saveDraft(p.draft),
  "mail.draftGet": (p: { id: string }) => {
    const d = drafts().find((x) => x.draftId === p.id);
    if (!d) throw fail("That draft no longer exists.");
    return { ...d.draft, draftId: d.draftId, messageId: d.messageId };
  },
  "mail.draftDelete": (p: { id: string }) => { put(DRAFTS, drafts().filter((d) => d.draftId !== p.id)); return null; },
  "mail.attachment": (p: { filename: string; id?: string }) => ({ path: `/home/user/Downloads/${p.filename}`, name: p.filename, size: 0 }),
  "mail.openSaved": () => gone("Opening a saved attachment"),
  "mail.openLink": () => gone("Opening links in your browser"),
  "mail.signature": () => ({ signature: get(SIG, () => "Suraj Sharma\nBuilding NOVA, a local-first AI assistant") }),
  "mail.setSignature": (p: { signature: string }) => ({ signature: put(SIG, String(p.signature ?? "").slice(0, 2000)) }),
};
