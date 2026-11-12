/** Pure text edits behind the notes toolbar: each takes the note text + selection and returns the new text + selection. */
export type Edit = { body: string; start: number; end: number };
export type Kind =
  | "bold" | "italic" | "strike" | "code"
  | "h1" | "h2" | "h3" | "bullet" | "number" | "task" | "quote"
  | "codeblock" | "hr" | "link" | "table" | "date";

const WRAP: Record<string, string> = { bold: "**", italic: "*", strike: "~~", code: "`" };
const PREFIX: Record<string, string> = { h1: "# ", h2: "## ", h3: "### ", bullet: "- ", task: "- [ ] ", quote: "> " };
const ANY_PREFIX = /^(#{1,6} |[-*+] \[[ xX]\] |[-*+] |\d+[.)] |> )/;

export function format(body: string, start: number, end: number, kind: Kind, now = new Date()): Edit {
  if (kind in WRAP) {
    const w = WRAP[kind], sel = body.slice(start, end);
    const inside = sel.startsWith(w) && sel.endsWith(w) && sel.length >= w.length * 2;
    const around = body.slice(start - w.length, start) === w && body.slice(end, end + w.length) === w;
    if (inside) return { body: body.slice(0, start) + sel.slice(w.length, -w.length) + body.slice(end), start, end: end - w.length * 2 };
    if (around) return { body: body.slice(0, start - w.length) + sel + body.slice(end + w.length), start: start - w.length, end: end - w.length };
    const text = sel || "text";
    return { body: body.slice(0, start) + w + text + w + body.slice(end), start: start + w.length, end: start + w.length + text.length };
  }
  if (kind in PREFIX || kind === "number") {
    const from = body.lastIndexOf("\n", start - 1) + 1;
    let to = body.indexOf("\n", end);
    if (to < 0) to = body.length;
    const lines = body.slice(from, to).split("\n");
    const want = (i: number) => (kind === "number" ? `${i + 1}. ` : PREFIX[kind]);
    const same = lines.every((l, i) => l.startsWith(want(i)));
    const out = lines.map((l, i) => (same ? l.slice(want(i).length) : want(i) + l.replace(ANY_PREFIX, ""))).join("\n");
    return { body: body.slice(0, from) + out + body.slice(to), start: from, end: from + out.length };
  }
  const ins = (text: string, s: number, e: number): Edit => ({ body: body.slice(0, start) + text + body.slice(end), start: start + s, end: start + e });
  const lead = start > 0 && body[start - 1] !== "\n" ? "\n" : "";
  switch (kind) {
    case "codeblock": { const t = body.slice(start, end) || "code"; return ins(`${lead}\`\`\`\n${t}\n\`\`\`\n`, lead.length + 4, lead.length + 4 + t.length); }
    case "hr": return ins(`${lead}\n---\n`, 0, lead.length + 5);
    case "link": { const t = body.slice(start, end) || "link text"; return ins(`[${t}](https://)`, t.length + 3, t.length + 11); }
    case "table": { const t = `${lead}| Column | Column |\n| --- | --- |\n| | |\n`; return ins(t, lead.length + 2, lead.length + 8); }
    default: { const d = now.toLocaleDateString([], { weekday: "long", day: "numeric", month: "long", year: "numeric" }); return ins(d, d.length, d.length); }
  }
}

/** Flip a `- [ ]` / `- [x]` checkbox on one line of the note. */
export function toggleTask(body: string, line: number, done: boolean): string {
  const lines = body.split("\n");
  if (lines[line] !== undefined) lines[line] = lines[line].replace(/\[[ xX]\]/, done ? "[x]" : "[ ]");
  return lines.join("\n");
}
