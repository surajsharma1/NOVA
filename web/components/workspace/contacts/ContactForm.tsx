"use client";
import { useState } from "react";
import { Button } from "@/components/Button";
import { Label, areaCls, inputCls } from "@/components/ui";
import type { ContactFields, ContactValue } from "@/lib/workspace";

type Key = "emails" | "phones" | "websites" | "addresses";
const TYPES: Record<Key, string[]> = { emails: ["home", "work", "other"], phones: ["mobile", "home", "work", "other"], websites: [""], addresses: ["home", "work", "other"] };
const TITLES: Record<Key, string> = { emails: "Email", phones: "Phone", websites: "Website", addresses: "Address" };
const blank = (k: Key): ContactValue => ({ value: "", type: TYPES[k][0] });

/** Full contact editor: names, organisation, any number of emails / phones / addresses / websites, birthday and notes. */
export function ContactForm({ initial, busy, onSave, onCancel }: { initial: ContactFields; busy: boolean; onSave: (f: ContactFields) => void; onCancel: () => void }) {
  const [f, setF] = useState<ContactFields>(() => ({ ...initial, emails: initial.emails?.length ? initial.emails : [blank("emails")], phones: initial.phones?.length ? initial.phones : [blank("phones")] }));
  const set = (patch: ContactFields) => setF((x) => ({ ...x, ...patch }));
  const setRow = (k: Key, i: number, patch: Partial<ContactValue>) => set({ [k]: (f[k] ?? []).map((r, j) => (j === i ? { ...r, ...patch } : r)) });
  const group = (k: Key) => (
    <Label text={TITLES[k]}>
      <div className="grid gap-2">
        {(f[k] ?? []).map((r, i) => (
          <div key={i} className="flex gap-2">
            {TYPES[k].length > 1 && (
              <select aria-label={`${TITLES[k]} type`} className={`${inputCls} !w-[96px] shrink-0`} value={r.type} onChange={(e) => setRow(k, i, { type: e.target.value })}>
                {TYPES[k].map((t) => <option key={t} value={t}>{t}</option>)}
              </select>
            )}
            <input aria-label={TITLES[k]} className={inputCls} value={r.value} onChange={(e) => setRow(k, i, { value: e.target.value })} placeholder={TITLES[k]} />
            <button type="button" aria-label={`Remove ${TITLES[k].toLowerCase()}`} className="cursor-pointer px-2 text-muted hover:text-ink" onClick={() => set({ [k]: (f[k] ?? []).filter((_, j) => j !== i) })}>×</button>
          </div>
        ))}
        <button type="button" className="w-fit cursor-pointer text-[13px] text-accent hover:underline" onClick={() => set({ [k]: [...(f[k] ?? []), blank(k)] })}>+ Add {TITLES[k].toLowerCase()}</button>
      </div>
    </Label>
  );
  return (
    <form className="grid gap-3" onSubmit={(e) => { e.preventDefault(); onSave(f); }}>
      <div className="grid grid-cols-2 gap-2">
        <Label text="First name"><input className={inputCls} value={f.first ?? ""} onChange={(e) => set({ first: e.target.value })} autoFocus /></Label>
        <Label text="Last name"><input className={inputCls} value={f.last ?? ""} onChange={(e) => set({ last: e.target.value })} /></Label>
        <Label text="Company"><input className={inputCls} value={f.org ?? ""} onChange={(e) => set({ org: e.target.value })} /></Label>
        <Label text="Job title"><input className={inputCls} value={f.title ?? ""} onChange={(e) => set({ title: e.target.value })} /></Label>
      </div>
      {group("emails")}{group("phones")}{group("addresses")}{group("websites")}
      <Label text="Birthday"><input type="date" className={inputCls} value={/^\d{4}-/.test(f.birthday ?? "") ? f.birthday : ""} onChange={(e) => set({ birthday: e.target.value })} /></Label>
      <Label text="Notes"><textarea className={`${areaCls} h-20`} value={f.notes ?? ""} onChange={(e) => set({ notes: e.target.value })} /></Label>
      <div className="flex justify-end gap-2"><Button onClick={onCancel}>Cancel</Button><Button kind="primary" type="submit" disabled={busy}>Save</Button></div>
    </form>
  );
}
