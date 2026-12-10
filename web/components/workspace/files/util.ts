import type { DriveFile, DriveScope } from "@/lib/workspace";

export const SCOPES: { id: DriveScope; label: string; icon: string }[] = [
  { id: "mydrive", label: "My Drive", icon: "🗂" }, { id: "shared", label: "Shared with me", icon: "👥" }, { id: "recent", label: "Recent", icon: "🕘" },
  { id: "starred", label: "Starred", icon: "⭐" }, { id: "trash", label: "Trash", icon: "🗑" },
];
export const TYPES = [["", "All"], ["docs", "Docs"], ["sheets", "Sheets"], ["slides", "Slides"], ["pdf", "PDFs"], ["images", "Images"], ["folders", "Folders"]] as const;
export const SORTS = [["modified", "Last modified"], ["name", "Name"], ["size", "Size"]] as const;
export const ICON: Record<DriveFile["kind"], string> = { folder: "📁", doc: "📄", sheet: "📊", slides: "📽", file: "📎" };
export const MAX_UPLOAD = 20 * 1024 * 1024;
const CHUNK = 1024 * 1024;

export const fileIcon = (f: DriveFile) => (f.kind === "file" && f.mime?.startsWith("image/") ? "🖼" : f.kind === "file" && f.mime === "application/pdf" ? "📕" : ICON[f.kind]);
export const when = (iso: string) => (iso ? new Date(iso).toLocaleDateString([], { day: "numeric", month: "short", year: "numeric" }) : "");

function toBase64(buf: ArrayBuffer): string {
  const a = new Uint8Array(buf);
  let s = "";
  for (let i = 0; i < a.length; i += 0x8000) s += String.fromCharCode(...a.subarray(i, i + 0x8000));
  return btoa(s);
}

/** Splits a file into base64 chunks for the bridge. */
export async function* chunks(file: File): AsyncGenerator<{ index: number; total: number; data: string }> {
  const total = Math.max(1, Math.ceil(file.size / CHUNK));
  for (let index = 0; index < total; index++) yield { index, total, data: toBase64(await file.slice(index * CHUNK, (index + 1) * CHUNK).arrayBuffer()) };
}
