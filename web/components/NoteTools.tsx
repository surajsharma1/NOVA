"use client";
import { useState } from "react";
import { Range } from "./Range";
import type { Kind } from "@/lib/noteFormat";
import { DEFAULT_STYLE, FONT_LABELS, type NoteStyle } from "@/lib/noteStyle";

const TOOLS: ({ kind: Kind; label: string; title: string; cls?: string } | "|")[] = [
  { kind: "h1", label: "H1", title: "Big heading" }, { kind: "h2", label: "H2", title: "Heading" }, { kind: "h3", label: "H3", title: "Small heading" }, "|",
  { kind: "bold", label: "B", title: "Bold (Ctrl+B)", cls: "font-bold" }, { kind: "italic", label: "I", title: "Italic (Ctrl+I)", cls: "italic" },
  { kind: "strike", label: "S", title: "Strikethrough", cls: "line-through" }, { kind: "code", label: "</>", title: "Inline code", cls: "font-mono text-[11px]" }, "|",
  { kind: "bullet", label: "• List", title: "Bulleted list" }, { kind: "number", label: "1. List", title: "Numbered list" },
  { kind: "task", label: "☑ To-do", title: "Checklist" }, { kind: "quote", label: "❝", title: "Quote" }, "|",
  { kind: "codeblock", label: "Code block", title: "Code block" }, { kind: "link", label: "Link", title: "Link" },
  { kind: "table", label: "Table", title: "Table" }, { kind: "hr", label: "―", title: "Divider line" }, { kind: "date", label: "Date", title: "Insert today's date" },
];

const btn = "h-8 min-w-8 shrink-0 cursor-pointer rounded-btn border border-transparent px-2 text-[12px] text-ink transition-colors hover:border-line hover:bg-raised/80";

export function Toolbar({ onFormat, style, onStyle }: { onFormat: (k: Kind) => void; style: NoteStyle; onStyle: (patch: Partial<NoteStyle>) => void }) {
  const [open, setOpen] = useState(false);
  const views: NoteStyle["view"][] = ["edit", "split", "preview"];
  return (
    <div className="relative">
      <div className="flex flex-wrap items-center gap-0.5">
        {TOOLS.map((t, i) => t === "|" ? <span key={i} className="mx-1 h-5 w-px bg-line" /> :
          <button key={t.kind} title={t.title} onMouseDown={(e) => e.preventDefault()} onClick={() => onFormat(t.kind)} className={`${btn} ${t.cls ?? ""}`}>{t.label}</button>)}
        <span className="flex-1" />
        <div className="flex overflow-hidden rounded-btn border border-line">
          {views.map((v) => <button key={v} onClick={() => onStyle({ view: v })}
            className={`h-8 cursor-pointer px-2.5 text-[12px] capitalize ${style.view === v ? "bg-accent/30 text-ink" : "text-muted hover:text-ink"}`}>{v === "edit" ? "Write" : v === "preview" ? "Read" : "Both"}</button>)}
        </div>
        <button title="Font, size and spacing" onClick={() => setOpen(!open)} className={`${btn} ml-1 ${open ? "!border-accent" : ""}`}>Aa  Style</button>
      </div>
      {open && <StylePanel style={style} onStyle={onStyle} onClose={() => setOpen(false)} />}
    </div>
  );
}

function Row({ label, children }: { label: string; children: React.ReactNode }) {
  return <div className="flex items-center gap-3"><span className="w-24 shrink-0 text-[12px] text-muted">{label}</span><div className="flex flex-1 flex-wrap items-center gap-1.5">{children}</div></div>;
}
const chip = (on: boolean) => `h-7 cursor-pointer rounded-btn border px-2.5 text-[12px] ${on ? "border-accent bg-accent/25" : "border-line text-muted hover:text-ink"}`;

function StylePanel({ style, onStyle, onClose }: { style: NoteStyle; onStyle: (p: Partial<NoteStyle>) => void; onClose: () => void }) {
  return (
    <div className="glass absolute right-0 top-10 z-20 flex w-[420px] flex-col gap-3 rounded-card p-4 shadow-2xl">
      <div className="flex items-center"><b className="flex-1 text-[14px]">How notes look</b><button onClick={onClose} className="cursor-pointer text-muted hover:text-ink">✕</button></div>
      <Row label="Font">{(Object.keys(FONT_LABELS) as NoteStyle["font"][]).map((f) =>
        <button key={f} className={chip(style.font === f)} onClick={() => onStyle({ font: f })}>{FONT_LABELS[f]}</button>)}</Row>
      <Row label="Your own font"><input defaultValue={style.custom} placeholder="e.g. Ubuntu, Fira Sans" maxLength={40}
        onBlur={(e) => onStyle({ custom: e.target.value.replace(/[^A-Za-z0-9 _-]/g, "").trim() })}
        className="h-7 w-full rounded-btn border border-line bg-transparent px-2 text-[12px] focus:border-accent" /></Row>
      <Row label={`Size  ${style.size}px`}><Range min={11} max={32} value={style.size} onChange={(e) => onStyle({ size: +e.target.value })} className="flex-1" /></Row>
      <Row label={`Line gap  ${style.lineHeight.toFixed(1)}`}><Range min={1.2} max={2.4} step={0.1} value={style.lineHeight} onChange={(e) => onStyle({ lineHeight: +e.target.value })} className="flex-1" /></Row>
      <Row label={`Paragraph gap  ${style.paragraphGap}`}><Range min={0} max={32} value={style.paragraphGap} onChange={(e) => onStyle({ paragraphGap: +e.target.value })} className="flex-1" /></Row>
      <Row label="Page width">{(["narrow", "normal", "wide", "full"] as const).map((w) => <button key={w} className={`${chip(style.width === w)} capitalize`} onClick={() => onStyle({ width: w })}>{w}</button>)}</Row>
      <Row label="Alignment">{(["left", "justify"] as const).map((a) => <button key={a} className={`${chip(style.align === a)} capitalize`} onClick={() => onStyle({ align: a })}>{a}</button>)}</Row>
      <button className="self-start text-[12px] text-muted underline hover:text-ink" onClick={() => onStyle({ ...DEFAULT_STYLE, view: style.view })}>Reset to default look</button>
    </div>
  );
}
