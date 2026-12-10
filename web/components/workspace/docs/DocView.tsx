"use client";
import { Fragment } from "react";
import type { DocBlock, DocRun } from "./types";

const HEAD: Record<string, string> = { title: "text-[26px] font-bold", subtitle: "text-[16px] text-muted", h1: "text-[22px] font-bold", h2: "text-[19px] font-bold", h3: "text-[16px] font-semibold", h4: "text-[15px] font-semibold", h5: "text-[14px] font-semibold", h6: "text-[13px] font-semibold" };

function Runs({ runs }: { runs: DocRun[] }) {
  return (
    <>
      {runs.map((r, i) => {
        let el = <>{r.t}</>;
        if (r.b) el = <strong>{el}</strong>;
        if (r.i) el = <em>{el}</em>;
        if (r.u) el = <u>{el}</u>;
        return r.link && /^https?:/i.test(r.link) ? <a key={i} className="text-accent underline" href={r.link} target="_blank" rel="noreferrer noopener">{el}</a> : <Fragment key={i}>{el}</Fragment>;
      })}
    </>
  );
}

/** Renders the structured blocks from docs.read: headings, bold/italic/underline/links, bulleted and numbered lists, tables. */
export function DocView({ blocks }: { blocks: DocBlock[] }) {
  const out: React.ReactNode[] = [];
  let n = 0;
  blocks.forEach((b, i) => {
    const pad = { paddingLeft: `${(b.level ?? 0) * 18 + (b.type === "ul" || b.type === "ol" ? 18 : 0)}px` };
    if (b.type === "ol") n += 1; else n = 0;
    if (b.type === "table") out.push(<div key={i} className="my-2 overflow-x-auto"><table className="w-full text-[13px]"><tbody>{(b.rows ?? []).map((r, ri) => <tr key={ri} className="border-b border-white/10">{r.map((c, ci) => <td key={ci} className="px-2 py-1 align-top">{c}</td>)}</tr>)}</tbody></table></div>);
    else if (b.type === "ul" || b.type === "ol") out.push(<div key={i} style={pad} className="relative py-0.5"><span className="absolute left-0 text-muted" style={{ left: `${(b.level ?? 0) * 18}px` }}>{b.type === "ul" ? "•" : `${n}.`}</span><Runs runs={b.runs} /></div>);
    else if (HEAD[b.type]) out.push(<div key={i} role="heading" aria-level={b.type.startsWith("h") ? Number(b.type[1]) : 1} className={`${HEAD[b.type]} mb-1 mt-3`}><Runs runs={b.runs} /></div>);
    else out.push(<p key={i} className="min-h-[1.2em] py-0.5"><Runs runs={b.runs} /></p>);
  });
  return <div className="break-words leading-relaxed">{out.length ? out : <p className="text-muted">This document is empty.</p>}</div>;
}
