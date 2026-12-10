export type DocRun = { t: string; b: boolean; i: boolean; u: boolean; link: string };
export type DocBlock = { type: string; level?: number; runs: DocRun[]; rows?: string[][] };
export type DocData = { title: string; text: string; blocks: DocBlock[]; words: number };
export type SheetTab = { id: number; title: string; rows: number; cols: number };
export type SheetMeta = { title: string; tabs: SheetTab[] };
