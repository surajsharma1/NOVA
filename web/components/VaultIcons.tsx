const PATHS = {
  folder: "M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z",
  file: "M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z M14 3v5h5",
  image: "M4 5h16v14H4z M8.5 10.5h.01 M4 17l5-5 4 4 3-3 4 4",
  archive: "M4 7h16v3H4z M5 10v9h14v-9 M10 14h4",
  plus: "M12 5v14 M5 12h14",
  trash: "M4 7h16 M9 7V4h6v3 M6 7l1 13h10l1-13 M10 11v6 M14 11v6",
  export: "M12 15V4 M8 8l4-4 4 4 M5 14v6h14v-6",
  edit: "M4 20h4L19 9l-4-4L4 16z",
  search: "M11 4a7 7 0 1 0 0 14 7 7 0 0 0 0-14z M21 21l-5-5",
  lock: "M6 11h12v9H6z M8 11V8a4 4 0 0 1 8 0v3",
  up: "M12 19V5 M6 11l6-6 6 6",
  external: "M14 4h6v6 M20 4l-9 9 M18 14v5H5V6h5",
  grid: "M4 4h7v7H4z M13 4h7v7h-7z M4 13h7v7H4z M13 13h7v7h-7z",
  shield: "M12 3l8 3v6c0 5-3.5 8-8 9-4.5-1-8-4-8-9V6z M9 12l2 2 4-4",
  key: "M14 10a4 4 0 1 0-3.9 4H11l1.5 1.5H14V17h1.5v1.5H18V16l-4-4",
  chevron: "M9 6l6 6-6 6",
} as const;

export type IconName = keyof typeof PATHS;

export function Icon({ name, size = 16, className = "" }: { name: IconName; size?: number; className?: string }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={1.7} strokeLinecap="round" strokeLinejoin="round"
      className={`shrink-0 ${className}`} aria-hidden="true"><path d={PATHS[name]} /></svg>
  );
}
