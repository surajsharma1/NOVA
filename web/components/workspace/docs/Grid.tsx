"use client";
import { useEffect, useRef, useState } from "react";
import { colName } from "./a1";

type Props = { values: string[][]; formulas: string[][]; r0: number; c0: number; rows: number; cols: number; onSave: (r: number, c: number, value: string) => Promise<void> };

/** A spreadsheet grid: click a cell to edit it (formulas show as typed), Enter or leaving the cell saves, Escape cancels. */
export function Grid({ values, formulas, r0, c0, rows, cols, onSave }: Props) {
  const [edit, setEdit] = useState<{ r: number; c: number; v: string } | null>(null);
  const field = useRef<HTMLInputElement>(null), cancelled = useRef(false);
  useEffect(() => { field.current?.focus(); field.current?.select(); }, [edit?.r, edit?.c]); // eslint-disable-line react-hooks/exhaustive-deps
  const cell = (m: string[][], r: number, c: number) => m[r]?.[c] ?? "";
  const commit = async () => {
    const e = edit;
    setEdit(null);
    if (cancelled.current) { cancelled.current = false; return; }
    if (e && e.v !== cell(formulas, e.r, e.c)) await onSave(r0 + e.r, c0 + e.c, e.v);
  };
  return (
    <div className="glass max-h-[52vh] overflow-auto rounded-card">
      <table className="border-collapse text-[13px]">
        <thead>
          <tr><th className="sticky left-0 top-0 z-20 w-10 bg-[#15151f] px-2 py-1" />{Array.from({ length: cols }, (_, c) => <th key={c} className="sticky top-0 z-10 min-w-[96px] bg-[#15151f] px-2 py-1 font-medium text-muted">{colName(c0 + c)}</th>)}</tr>
        </thead>
        <tbody>
          {Array.from({ length: rows }, (_, r) => (
            <tr key={r}>
              <th className="sticky left-0 z-10 bg-[#15151f] px-2 py-1 text-right font-medium text-muted">{r0 + r + 1}</th>
              {Array.from({ length: cols }, (_, c) => {
                const editing = edit?.r === r && edit.c === c;
                return (
                  <td key={c} className={`h-8 border border-white/10 p-0 ${editing ? "outline outline-2 outline-accent" : "cursor-cell hover:bg-white/[0.06]"}`} onClick={() => !editing && setEdit({ r, c, v: cell(formulas, r, c) })}>
                    {editing ? (
                      <input ref={field} value={edit.v} className="h-8 w-full min-w-[96px] bg-black/40 px-2 text-ink" aria-label={`Cell ${colName(c0 + c)}${r0 + r + 1}`}
                        onChange={(e) => setEdit({ ...edit, v: e.target.value })} onBlur={() => void commit()}
                        onKeyDown={(e) => { if (e.key === "Enter") e.currentTarget.blur(); if (e.key === "Escape") { cancelled.current = true; e.currentTarget.blur(); } }} />
                    ) : <div className="max-w-[240px] truncate px-2 py-1" title={cell(values, r, c)}>{cell(values, r, c)}</div>}
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
