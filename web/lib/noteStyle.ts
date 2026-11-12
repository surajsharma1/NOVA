import type { CSSProperties } from "react";

export type NoteStyle = {
  font: "sans" | "serif" | "mono" | "rounded" | "handwriting"; custom: string; size: number; lineHeight: number;
  width: "narrow" | "normal" | "wide" | "full"; align: "left" | "justify"; view: "edit" | "split" | "preview"; paragraphGap: number;
};

export const DEFAULT_STYLE: NoteStyle = { font: "sans", custom: "", size: 15, lineHeight: 1.7, width: "normal", align: "left", view: "split", paragraphGap: 10 };

export const FONT_STACKS: Record<NoteStyle["font"], string> = {
  sans: 'Inter, "Noto Sans", system-ui, sans-serif',
  serif: 'Georgia, "Noto Serif", "DejaVu Serif", serif',
  mono: '"JetBrains Mono", "Fira Code", "DejaVu Sans Mono", monospace',
  rounded: 'Nunito, Quicksand, "Noto Sans", system-ui, sans-serif',
  handwriting: '"Comic Neue", "Comic Sans MS", "Caveat", cursive',
};
export const FONT_LABELS: Record<NoteStyle["font"], string> = { sans: "Sans", serif: "Serif", mono: "Mono", rounded: "Rounded", handwriting: "Handwriting" };
export const WIDTHS: Record<NoteStyle["width"], string> = { narrow: "560px", normal: "760px", wide: "980px", full: "100%" };

/** CSS variables read by `.md` and the editor, so the editor and the formatted view always match. */
export function styleVars(s: NoteStyle): CSSProperties {
  const family = s.custom.trim() ? `"${s.custom.trim()}", ${FONT_STACKS[s.font]}` : FONT_STACKS[s.font];
  return { "--n-font": family, "--n-size": `${s.size}px`, "--n-lh": String(s.lineHeight), "--n-gap": `${s.paragraphGap}px`, "--n-align": s.align } as CSSProperties;
}
