import type { ReactNode } from "react";

export const inputCls =
  "h-10 w-full rounded-btn border border-white/15 bg-white/[0.06] px-3 text-ink shadow-[inset_0_1px_0_rgba(255,255,255,0.12)] placeholder:text-muted focus:border-accent";
export const areaCls = "w-full resize-none rounded-btn border border-white/15 bg-white/[0.06] p-3 text-ink shadow-[inset_0_1px_0_rgba(255,255,255,0.12)] placeholder:text-muted focus:border-accent";

/** The one look for every tab, filter and toggle pill in NOVA: selected = accent fill + accent border, else a light glass pill. */
export const chip = (on: boolean) =>
  `cursor-pointer rounded-full border px-3.5 py-1.5 text-[13px] font-medium text-ink transition-colors duration-150 disabled:cursor-default disabled:opacity-50 ${on ? "border-accent bg-accent/30 shadow-[0_0_0_1px_rgba(124,92,255,.35)]" : "border-white/20 bg-white/[0.08] hover:bg-white/[0.16]"}`;
/** The one look for a clickable list row (documents, files, songs…). */
export const rowCls = "glass w-full cursor-pointer truncate rounded-btn px-4 py-2.5 text-left text-ink transition-colors duration-150 hover:bg-white/[0.14]";

/** A page inside an app window. The window's title bar already names the app, so the heading is for screen readers only;
 *  the header row shows just the page's actions. Content scrolls inside the window (with a soft fade at the bottom edge
 *  and room below the last item); `fit` pages instead fill the window exactly and manage their own scrolling. */
export function Page({ title, actions, children, fit = false }: { title: string; actions?: ReactNode; children: ReactNode; fit?: boolean }) {
  return (
    <div className="flex h-full min-h-0 flex-col">
      <h1 className="sr-only">{title}</h1>
      {actions && <div className="flex shrink-0 items-center justify-end gap-3 px-[var(--gutter)] pb-3">{actions}</div>}
      <div className={`min-h-0 flex-1 px-[var(--gutter)] ${fit ? "overflow-hidden pb-5" : "scroll-fade overflow-y-auto overflow-x-hidden pb-10 pt-1"}`}>{children}</div>
    </div>
  );
}

export function Label({ text, children }: { text: string; children: ReactNode }) {
  return (
    <label className="block">
      <span className="mb-1 block text-[12px] text-muted">{text}</span>
      {children}
    </label>
  );
}

export function Tag({ children, tone = "muted" }: { children: ReactNode; tone?: "muted" | "ok" | "danger" | "accent" }) {
  const c = { muted: "bg-raised text-muted", ok: "bg-ok/15 text-ok", danger: "bg-danger/15 text-danger", accent: "bg-accent/15 text-accent" }[tone];
  return <span className={`rounded-full px-2 py-0.5 text-[11px] ${c}`}>{children}</span>;
}

/** Centered message for "nothing here", "loading" and error states: always in the middle of the space it fills, never top-left. */
export function Empty({ children, title, tone = "empty", action, className = "" }:
  { children?: ReactNode; title?: string; tone?: "empty" | "error"; action?: ReactNode; className?: string }) {
  return (
    <div role={tone === "error" ? "alert" : "status"} className={`grid min-h-[40vh] w-full place-items-center px-4 py-8 text-center ${className}`}>
      <div className="flex max-w-md flex-col items-center gap-2">
        {title && <h2 className={`text-[16px] font-semibold ${tone === "error" ? "text-danger" : ""}`}>{title}</h2>}
        {children && <p className="text-muted">{children}</p>}
        {action && <div className="mt-2 flex flex-wrap justify-center gap-2">{action}</div>}
      </div>
    </div>
  );
}

/** The one look for a list item that has text on the left and small actions on the right. */
export const itemCls = "glass flex items-center gap-3 rounded-btn px-4 py-2.5 [&_button]:!h-8 [&_button]:!px-4 [&_button]:!text-[13px]";
