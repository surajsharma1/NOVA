"use client";
import { Button } from "@/components/Button";
import { chip } from "@/components/ui";
import { useNotify } from "@/lib/toast";
import type { ContactFull, ContactLabel } from "@/lib/workspace";
import { Avatar } from "./Avatar";
import { label } from "./util";

const fmtBday = (b: string) => {
  const m = /^(\d{4}|-)-(\d{2})-(\d{2})$/.exec(b); if (!m) return b;
  return new Date(2000, +m[2] - 1, +m[3]).toLocaleDateString([], { day: "numeric", month: "long" }) + (m[1] !== "-" ? `, ${m[1]}` : "");
};

function Row({ title, value, type, href, onCopy }: { title: string; value: string; type?: string; href?: string; onCopy: (v: string) => void }) {
  return (
    <div className="flex items-start gap-2 py-1.5">
      <div className="min-w-0 flex-1">
        <div className="text-[11px] uppercase tracking-wide text-muted">{title}{type ? ` · ${type}` : ""}</div>
        {href ? <a className="break-words text-accent hover:underline" href={href}>{value}</a> : <div className="break-words">{value}</div>}
      </div>
      <button type="button" aria-label={`Copy ${title.toLowerCase()}`} className="cursor-pointer text-[12px] text-muted hover:text-ink" onClick={() => onCopy(value)}>Copy</button>
    </div>
  );
}

/** Everything about one contact, with one-click email / call / copy and label membership. */
export function ContactDetail({ c, labels, canEdit, onEdit, onDelete, onStar, onToggleLabel, onClose }: {
  c: ContactFull; labels: ContactLabel[]; canEdit: boolean; onEdit: () => void; onDelete: () => void; onStar: () => void; onToggleLabel: (id: string, on: boolean) => void; onClose: () => void;
}) {
  const notify = useNotify();
  const copy = (v: string) => { void navigator.clipboard?.writeText(v).then(() => notify("Copied"), () => notify("Couldn't copy")); };
  const web = (u: string) => (/^https?:\/\//i.test(u) ? u : `https://${u}`);
  const userLabels = labels.filter((l) => !l.system);
  return (
    <div className="glass grid content-start gap-3 rounded-card p-4">
      <div className="flex items-center gap-3">
        <button type="button" className="cursor-pointer text-[13px] text-muted hover:text-ink md:hidden" onClick={onClose}>← Back</button>
        <Avatar c={c} size={56} />
        <div className="min-w-0 flex-1">
          <div className="truncate text-[18px] font-bold">{label(c)}</div>
          <div className="truncate text-[13px] text-muted">{[c.title, c.org].filter(Boolean).join(" · ")}</div>
        </div>
        {canEdit && <button type="button" aria-pressed={c.starred} aria-label={c.starred ? "Remove star" : "Add star"} className={`cursor-pointer text-[20px] ${c.starred ? "text-yellow-300" : "text-muted"}`} onClick={onStar}>{c.starred ? "★" : "☆"}</button>}
      </div>
      <div className="flex flex-wrap gap-2">
        {c.email && <a href={`mailto:${c.email}`}><Button kind="primary" tabIndex={-1}>Email</Button></a>}
        {c.phone && <a href={`tel:${c.phone.replace(/[^+\d]/g, "")}`}><Button tabIndex={-1}>Call</Button></a>}
        {canEdit && <Button onClick={onEdit}>Edit</Button>}
        {canEdit && <Button kind="danger" onClick={onDelete}>Delete</Button>}
      </div>
      <div className="divide-y divide-white/10">
        {c.emails.map((e) => <Row key={e.value} title="Email" value={e.value} type={e.type} href={`mailto:${e.value}`} onCopy={copy} />)}
        {c.phones.map((p) => <Row key={p.value} title="Phone" value={p.value} type={p.type} href={`tel:${p.value.replace(/[^+\d]/g, "")}`} onCopy={copy} />)}
        {c.addresses.map((a) => <Row key={a.value} title="Address" value={a.value} type={a.type} onCopy={copy} />)}
        {c.websites.map((w) => <Row key={w.value} title="Website" value={w.value} href={web(w.value)} onCopy={copy} />)}
        {c.birthday && <Row title="Birthday" value={fmtBday(c.birthday)} onCopy={copy} />}
        {c.notes && <Row title="Notes" value={c.notes} onCopy={copy} />}
      </div>
      {canEdit && userLabels.length > 0 && (
        <div>
          <div className="mb-1.5 text-[11px] uppercase tracking-wide text-muted">Labels</div>
          <div className="flex flex-wrap gap-1.5">
            {userLabels.map((l) => { const on = c.labels.includes(l.id); return <button key={l.id} type="button" aria-pressed={on} className={chip(on)} onClick={() => onToggleLabel(l.id, !on)}>{l.name}</button>; })}
          </div>
        </div>
      )}
    </div>
  );
}
