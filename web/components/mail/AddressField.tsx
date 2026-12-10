"use client";
import { useId, useMemo, useState } from "react";
import { inputCls } from "@/components/ui";
import type { Contact } from "@/lib/workspace";

const MAX_SUGGESTIONS = 6;

/** An address box (comma-separated) that suggests people from your contacts as you type the part after the last comma. */
export function AddressField({ label, value, onChange, contacts, autoFocus = false }: { label: string; value: string; onChange: (v: string) => void; contacts: Contact[]; autoFocus?: boolean }) {
  const id = useId();
  const [focus, setFocus] = useState(false), [active, setActive] = useState(0);
  const cut = value.lastIndexOf(",") + 1;
  const token = value.slice(cut).trim().toLowerCase();
  const hits = useMemo(() => (token.length < 1 ? [] : contacts.filter((c) => c.email && `${c.name} ${c.email}`.toLowerCase().includes(token)).slice(0, MAX_SUGGESTIONS)), [contacts, token]);
  const show = focus && hits.length > 0;

  const pick = (c: Contact) => {
    const entry = c.name ? `${/[",]/.test(c.name) ? `"${c.name.replace(/"/g, "")}"` : c.name} <${c.email}>` : c.email;
    onChange(`${value.slice(0, cut)}${cut ? " " : ""}${entry}, `);
    setActive(0);
  };
  const key = (e: React.KeyboardEvent) => {
    if (!show) return;
    if (e.key === "ArrowDown") { e.preventDefault(); setActive((a) => (a + 1) % hits.length); }
    else if (e.key === "ArrowUp") { e.preventDefault(); setActive((a) => (a + hits.length - 1) % hits.length); }
    else if (e.key === "Enter" || e.key === "Tab") { e.preventDefault(); pick(hits[active] ?? hits[0]); }
    else if (e.key === "Escape") { e.stopPropagation(); setFocus(false); }
  };

  return (
    <div className="relative flex items-center gap-2">
      <label htmlFor={id} className="w-10 shrink-0 text-[12px] text-muted">{label}</label>
      <input id={id} className={inputCls} value={value} autoFocus={autoFocus} spellCheck={false} autoComplete="off" role="combobox" aria-expanded={show} aria-controls={`${id}-list`}
        aria-autocomplete="list" onChange={(e) => { onChange(e.target.value); setActive(0); }} onFocus={() => setFocus(true)} onBlur={() => setTimeout(() => setFocus(false), 120)} onKeyDown={key} />
      {show && (
        <ul id={`${id}-list`} role="listbox" className="glass absolute left-12 right-0 top-11 z-40 overflow-hidden rounded-btn !bg-[#1b1e27]">
          {hits.map((c, i) => (
            <li key={c.id} role="option" aria-selected={i === active} onMouseDown={(e) => { e.preventDefault(); pick(c); }} className={`flex cursor-pointer justify-between gap-3 px-3 py-1.5 ${i === active ? "bg-white/10" : ""}`}>
              <span className="truncate">{c.name || c.email}</span><span className="truncate text-[12px] text-muted">{c.name ? c.email : ""}</span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
