export const colName = (i: number): string => { let s = "", n = i + 1; while (n > 0) { const r = (n - 1) % 26; s = String.fromCharCode(65 + r) + s; n = Math.floor((n - 1) / 26); } return s; };
export const colIndex = (s: string) => [...s.toUpperCase()].reduce((n, c) => n * 26 + c.charCodeAt(0) - 64, 0) - 1;
export const quoteTab = (t: string) => `'${t.replace(/'/g, "''")}'`;

export type Window = { r0: number; c0: number; rows: number; cols: number };
export const MAX_ROWS = 200, MAX_COLS = 50;

/** "B2:F20" (or "C5") to a window; null when it isn't a valid A1 range within the engine's limits. */
export function parseWindow(text: string): Window | null {
  const m = /^\s*([A-Za-z]{1,3})(\d{1,6})(?::([A-Za-z]{1,3})(\d{1,6}))?\s*$/.exec(text);
  if (!m) return null;
  const c0 = colIndex(m[1]), r0 = Number(m[2]) - 1, c1 = m[3] ? colIndex(m[3]) : c0, r1 = m[4] ? Number(m[4]) - 1 : r0;
  const rows = r1 - r0 + 1, cols = c1 - c0 + 1;
  return r0 < 0 || rows < 1 || cols < 1 || rows > MAX_ROWS || cols > MAX_COLS ? null : { r0, c0, rows, cols };
}
export const windowText = (w: Window) => `${colName(w.c0)}${w.r0 + 1}:${colName(w.c0 + w.cols - 1)}${w.r0 + w.rows}`;
export const cellRef = (tab: string, r: number, c: number) => `${quoteTab(tab)}!${colName(c)}${r + 1}`;
