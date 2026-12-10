"use client";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Button } from "@/components/Button";
import { Confirm } from "@/components/Confirm";
import { Empty, inputCls } from "@/components/ui";
import { api } from "@/lib/bridge";
import { useNotify, useToast } from "@/lib/toast";
import type { AcctId, ContactFields, ContactFull, ContactLabel } from "@/lib/workspace";
import { Avatar } from "./contacts/Avatar";
import { ContactDetail } from "./contacts/ContactDetail";
import { ContactForm } from "./contacts/ContactForm";
import { Duplicates } from "./contacts/Duplicates";
import { LabelsBar } from "./contacts/LabelsBar";
import { LETTERS, findDuplicates, groupByLetter, label, toFields } from "./contacts/util";
import { parseVcf, toVcf } from "./contacts/vcard";

const MAX_IMPORT = 200;
const ID = (provider: AcctId) => ({ provider });
type Mode = "view" | "edit" | "new";

export function ContactsTab({ provider }: { provider: AcctId }) {
  const toast = useToast(), notify = useNotify(), canEdit = provider === "google";
  const [rows, setRows] = useState<ContactFull[] | null>(null), [labels, setLabels] = useState<ContactLabel[]>([]);
  const [q, setQ] = useState(""), [active, setActive] = useState(""), [selId, setSelId] = useState(""), [mode, setMode] = useState<Mode>("view");
  const [checked, setChecked] = useState<ReadonlySet<string>>(new Set()), [busy, setBusy] = useState(false), [showDupes, setShowDupes] = useState(false);
  const [del, setDel] = useState<ContactFull | null>(null), [delLabel, setDelLabel] = useState<ContactLabel | null>(null);
  const listRef = useRef<HTMLDivElement>(null), fileRef = useRef<HTMLInputElement>(null);

  const load = useCallback(() => Promise.all([api<ContactFull[]>("contacts.list", { ...ID(provider) }), api<ContactLabel[]>("contacts.labels", { ...ID(provider) })])
    .then(([r, l]) => { setRows(r); setLabels(l); }).catch((e) => { setRows([]); toast(e); }), [provider, toast]);
  useEffect(() => { setRows(null); setSelId(""); setActive(""); setChecked(new Set()); void load(); }, [load]);

  const shown = useMemo(() => {
    const s = q.trim().toLowerCase();
    return (rows ?? []).filter((c) => (!active || c.labels.includes(active) || (active === "starred" && c.starred))
      && (!s || [c.name, c.org, ...c.emails.map((e) => e.value), ...c.phones.map((p) => p.value)].join(" ").toLowerCase().includes(s)));
  }, [rows, q, active]);
  const groups = useMemo(() => groupByLetter(shown), [shown]);
  const dupes = useMemo(() => findDuplicates(rows ?? []), [rows]);
  const sel = rows?.find((c) => c.id === selId);

  const run = async (fn: () => Promise<unknown>, done?: string) => {
    setBusy(true);
    try { await fn(); if (done) notify(done); await load(); return true; } catch (e) { toast(e); return false; } finally { setBusy(false); }
  };
  const save = async (f: ContactFields) => {
    let id = selId;
    const ok = await run(async () => {
      const c = mode === "new" ? await api<ContactFull>("contacts.create", { ...ID(provider), fields: f }) : await api<ContactFull>("contacts.update", { ...ID(provider), id: selId, fields: f });
      id = c.id;
    }, mode === "new" ? "Contact created" : "Contact saved");
    if (ok) { setSelId(id); setMode("view"); }
  };
  const remove = async () => {
    const c = del; setDel(null);
    if (c && await run(() => api("contacts.delete", { ...ID(provider), id: c.id }), "Contact deleted")) setSelId("");
  };
  const members = (id: string, c: ContactFull, on: boolean) => run(() => api("contacts.labelMembers", { ...ID(provider), id, [on ? "add" : "remove"]: [c.id] }));
  const merge = (g: ContactFull[]) => run(() => api("contacts.merge", { ...ID(provider), ids: g.map((c) => c.id) }), "Contacts merged");

  const exportVcf = () => {
    const list = checked.size ? (rows ?? []).filter((c) => checked.has(c.id)) : shown;
    if (!list.length) { notify("Nothing to export"); return; }
    const url = URL.createObjectURL(new Blob([toVcf(list)], { type: "text/vcard" }));
    const a = Object.assign(document.createElement("a"), { href: url, download: "contacts.vcf" });
    document.body.appendChild(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(url), 1000);
  };
  const importVcf = async (file: File | undefined) => {
    if (!file) return;
    const cards = parseVcf(await file.text()).slice(0, MAX_IMPORT);
    if (!cards.length) { notify("No contacts found in that file"); return; }
    let ok = 0;
    await run(async () => { for (const fields of cards) { try { await api("contacts.create", { ...ID(provider), fields }); ok += 1; } catch { /* skip an invalid card, report the count */ } } });
    notify(`Imported ${ok} of ${cards.length} contacts`);
  };
  const jump = (l: string) => listRef.current?.querySelector(`[data-letter="${l}"]`)?.scrollIntoView({ block: "start" });
  const toggle = (id: string) => setChecked((s) => { const n = new Set(s); if (n.has(id)) n.delete(id); else n.add(id); return n; });
  const editing = mode !== "view";
  const present = new Set(groups.map(([l]) => l));

  return (
    <div className="grid gap-3">
      <div className="flex flex-wrap items-center gap-2">
        <input className={`${inputCls} !w-auto min-w-[200px] flex-1`} value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search contacts" aria-label="Search contacts" />
        {canEdit && <Button kind="primary" onClick={() => { setSelId(""); setMode("new"); }}>New contact</Button>}
        {canEdit && <Button onClick={() => fileRef.current?.click()} disabled={busy}>Import .vcf</Button>}
        <Button onClick={exportVcf}>{checked.size ? `Export ${checked.size}` : "Export .vcf"}</Button>
        {canEdit && dupes.length > 0 && <Button onClick={() => setShowDupes((v) => !v)}>Merge duplicates · {dupes.length}</Button>}
        <input ref={fileRef} type="file" accept=".vcf,text/vcard" hidden aria-label="Import vCard file" onChange={(e) => { void importVcf(e.target.files?.[0]); e.target.value = ""; }} />
      </div>
      {showDupes && canEdit && <Duplicates groups={dupes} busy={busy} onMerge={(g) => void merge(g)} onClose={() => setShowDupes(false)} />}
      <div className="grid gap-3 md:grid-cols-[170px_minmax(0,1fr)_minmax(0,340px)]">
        <LabelsBar labels={labels} active={active} total={rows?.length ?? 0} canEdit={canEdit} onPick={setActive}
          onCreate={(name) => void run(() => api("contacts.labelCreate", { ...ID(provider), name }), "Label created")}
          onRename={(id, name) => void run(() => api("contacts.labelRename", { ...ID(provider), id, name }), "Label renamed")} onDelete={setDelLabel} />
        <div className={`flex min-w-0 gap-1 ${sel || editing ? "hidden md:flex" : ""}`}>
          <div ref={listRef} className="max-h-[62vh] min-w-0 flex-1 overflow-y-auto">
            {rows === null ? <Empty>Loading…</Empty> : shown.length === 0 ? <Empty>{rows.length ? "No contacts match" : "No contacts yet"}</Empty> : groups.map(([l, list]) => (
              <section key={l} data-letter={l}>
                <h3 className="sticky top-0 z-10 bg-bg/80 px-2 py-1 text-[12px] font-bold text-accent backdrop-blur">{l}</h3>
                <ul>
                  {list.map((c) => (
                    <li key={c.id} className={`flex items-center gap-3 rounded-btn px-2 py-1.5 ${c.id === selId ? "bg-white/[0.14]" : "hover:bg-white/[0.08]"}`}>
                      <input type="checkbox" aria-label={`Select ${label(c)}`} checked={checked.has(c.id)} onChange={() => toggle(c.id)} />
                      <button type="button" className="flex min-w-0 flex-1 cursor-pointer items-center gap-3 text-left" onClick={() => { setSelId(c.id); setMode("view"); }}>
                        <Avatar c={c} />
                        <span className="min-w-0 flex-1"><span className="block truncate font-medium">{label(c)}</span><span className="block truncate text-[12px] text-muted">{c.email || c.phone}</span></span>
                      </button>
                    </li>
                  ))}
                </ul>
              </section>
            ))}
          </div>
          <div aria-label="Jump to letter" className="hidden max-h-[62vh] flex-col justify-between overflow-hidden text-[10px] text-muted sm:flex">
            {LETTERS.map((l) => <button key={l} type="button" disabled={!present.has(l)} className="cursor-pointer px-1 leading-none hover:text-ink disabled:cursor-default disabled:opacity-30" onClick={() => jump(l)}>{l}</button>)}
          </div>
        </div>
        <div className={sel || editing ? "" : "hidden md:block"}>
          {editing ? (
            <div className="glass rounded-card p-4"><h3 className="mb-3 font-bold">{mode === "new" ? "New contact" : "Edit contact"}</h3>
              <ContactForm key={mode === "new" ? "new" : selId} initial={mode === "edit" && sel ? toFields(sel) : {}} busy={busy} onSave={(f) => void save(f)} onCancel={() => setMode("view")} /></div>
          ) : sel ? (
            <ContactDetail c={sel} labels={labels} canEdit={canEdit} onEdit={() => setMode("edit")} onDelete={() => setDel(sel)} onClose={() => setSelId("")}
              onStar={() => void members("starred", sel, !sel.starred)} onToggleLabel={(id, on) => void members(id, sel, on)} />
          ) : <Empty>Select a contact</Empty>}
        </div>
      </div>
      <Confirm open={!!del} title="Delete contact" message={`Delete ${del ? label(del) : ""}? This also removes it from your Google account.`} onConfirm={() => void remove()} onCancel={() => setDel(null)} />
      <Confirm open={!!delLabel} title="Delete label" message={`Delete the label "${delLabel?.name ?? ""}"? The contacts in it are kept.`}
        onConfirm={() => { const l = delLabel; setDelLabel(null); if (l) { setActive(""); void run(() => api("contacts.labelDelete", { ...ID(provider), id: l.id }), "Label deleted"); } }} onCancel={() => setDelLabel(null)} />
    </div>
  );
}
