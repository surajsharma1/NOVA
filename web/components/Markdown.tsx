"use client";
import { Fragment, type ReactNode } from "react";

/* A small, safe Markdown renderer for notes and AI answers. It builds React elements only (never raw HTML), and
   links are shown but not followed, so nothing in a note can run code or navigate the window. */

const INLINE: [RegExp, (m: RegExpExecArray, k: string) => ReactNode][] = [
  [/`([^`\n]+)`/, (m, k) => <code key={k}>{m[1]}</code>],
  [/\*\*(?=\S)(.+?)\*\*/, (m, k) => <strong key={k}>{inline(m[1], k)}</strong>],
  [/__(?=\S)(.+?)__/, (m, k) => <strong key={k}>{inline(m[1], k)}</strong>],
  [/~~(?=\S)(.+?)~~/, (m, k) => <del key={k}>{inline(m[1], k)}</del>],
  [/\*(?=[^\s*])(.+?)\*/, (m, k) => <em key={k}>{inline(m[1], k)}</em>],
  [/(?<![\w])_(?=[^\s_])(.+?)_(?![\w])/, (m, k) => <em key={k}>{inline(m[1], k)}</em>],
  [/\[([^\]\n]+)\]\((https?:\/\/[^\s)]+)\)/, (m, k) => <span key={k} className="md-link" title={m[2]}>{inline(m[1], k)}</span>],
];

function inline(text: string, base = "i"): ReactNode[] {
  const out: ReactNode[] = [];
  let rest = text, n = 0;
  while (rest) {
    let best: { m: RegExpExecArray; fn: (typeof INLINE)[number][1] } | null = null;
    for (const [re, fn] of INLINE) {
      const m = re.exec(rest);
      if (m && (!best || m.index < best.m.index)) best = { m, fn };
    }
    if (!best) { out.push(rest); break; }
    if (best.m.index) out.push(rest.slice(0, best.m.index));
    out.push(best.fn(best.m, `${base}.${n++}`));
    rest = rest.slice(best.m.index + best.m[0].length);
  }
  return out;
}

type Block =
  | { t: "h"; level: number; text: string }
  | { t: "p"; lines: string[] }
  | { t: "code"; text: string }
  | { t: "quote"; lines: string[] }
  | { t: "hr" }
  | { t: "table"; rows: string[][] }
  | { t: "list"; items: { depth: number; ordered: boolean; text: string; task: null | boolean; line: number }[] };

const LIST = /^(\s*)([-*+]|\d+[.)])\s+(?:\[([ xX])\]\s+)?(.*)$/;
const cells = (l: string) => l.trim().replace(/^\||\|$/g, "").split("|").map((c) => c.trim());

function parse(src: string): Block[] {
  const lines = src.replace(/\r\n?/g, "\n").split("\n");
  const blocks: Block[] = [];
  for (let i = 0; i < lines.length; i++) {
    const l = lines[i];
    if (!l.trim()) continue;
    if (/^```/.test(l)) {
      const body: string[] = [];
      for (i++; i < lines.length && !/^```/.test(lines[i]); i++) body.push(lines[i]);
      blocks.push({ t: "code", text: body.join("\n") });
      continue;
    }
    const h = /^(#{1,6})\s+(.*)$/.exec(l);
    if (h) { blocks.push({ t: "h", level: h[1].length, text: h[2] }); continue; }
    if (/^\s*([-*_])(\s*\1){2,}\s*$/.test(l)) { blocks.push({ t: "hr" }); continue; }
    if (/^>/.test(l)) {
      const q: string[] = [];
      for (; i < lines.length && /^>/.test(lines[i]); i++) q.push(lines[i].replace(/^>\s?/, ""));
      i--; blocks.push({ t: "quote", lines: q });
      continue;
    }
    if (l.includes("|") && /^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$/.test(lines[i + 1] ?? "")) {
      const rows = [cells(l)];
      for (i += 2; i < lines.length && lines[i].includes("|") && lines[i].trim(); i++) rows.push(cells(lines[i]));
      i--; blocks.push({ t: "table", rows });
      continue;
    }
    if (LIST.test(l)) {
      const items: Extract<Block, { t: "list" }>["items"] = [];
      for (; i < lines.length; i++) {
        const m = LIST.exec(lines[i]);
        if (!m) break;
        items.push({ depth: Math.min(3, Math.floor(m[1].replace(/\t/g, "  ").length / 2)), ordered: /\d/.test(m[2]), text: m[4],
          task: m[3] === undefined ? null : m[3] !== " ", line: i });
      }
      i--; blocks.push({ t: "list", items });
      continue;
    }
    const p: string[] = [];
    for (; i < lines.length && lines[i].trim() && !/^(#{1,6}\s|```|>|\s*([-*+]|\d+[.)])\s)/.test(lines[i]); i++) p.push(lines[i]);
    i--; blocks.push({ t: "p", lines: p });
  }
  return blocks;
}

export function Markdown({ text, onToggleTask, className = "" }: { text: string; onToggleTask?: (line: number, done: boolean) => void; className?: string }) {
  return (
    <div className={`md ${className}`}>
      {parse(text).map((b, i) => {
        const k = `b${i}`;
        switch (b.t) {
          case "h": { const H = `h${Math.min(b.level, 4)}` as "h1"; return <H key={k}>{inline(b.text, k)}</H>; }
          case "hr": return <hr key={k} />;
          case "code": return <pre key={k}><code>{b.text}</code></pre>;
          case "quote": return <blockquote key={k}>{b.lines.map((l, j) => <Fragment key={j}>{j > 0 && <br />}{inline(l, `${k}.${j}`)}</Fragment>)}</blockquote>;
          case "table": return (
            <table key={k}><thead><tr>{b.rows[0].map((c, j) => <th key={j}>{inline(c, `${k}h${j}`)}</th>)}</tr></thead>
              <tbody>{b.rows.slice(1).map((r, j) => <tr key={j}>{r.map((c, x) => <td key={x}>{inline(c, `${k}.${j}.${x}`)}</td>)}</tr>)}</tbody></table>);
          case "list": return (
            <ul key={k} className="md-list">
              {b.items.map((it, j) => (
                <li key={j} style={{ marginLeft: it.depth * 20 }} className={it.task !== null ? "md-task" : ""}>
                  {it.task !== null
                    ? <input type="checkbox" checked={it.task} disabled={!onToggleTask} onChange={() => onToggleTask?.(it.line, !it.task)} />
                    : <span className="md-bullet">{it.ordered ? `${b.items.slice(0, j + 1).filter((x) => x.depth === it.depth && x.ordered).length}.` : "•"}</span>}
                  <span className={it.task ? "md-done" : ""}>{inline(it.text, `${k}.${j}`)}</span>
                </li>
              ))}
            </ul>);
          default: return <p key={k}>{b.lines.map((l, j) => <Fragment key={j}>{j > 0 && <br />}{inline(l, `${k}.${j}`)}</Fragment>)}</p>;
        }
      })}
    </div>
  );
}
