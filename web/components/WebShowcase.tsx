"use client";
import { useRouter } from "next/navigation";
import { IS_WEB } from "./web/webMode";
import { useFloat } from "./web/FloatingTabs";

export { IS_WEB };
const REPO = "https://github.com/surajsharma1/NOVA";
const btn = "metal-lite inline-flex cursor-pointer items-center gap-1.5 whitespace-nowrap rounded-full px-3.5 py-1.5 text-[13px] font-medium";

/** Top-bar buttons that only the web demo has: Ask AI, Guide, Vault and the GitHub star. The guide offers the floating tabs and the desktop view. */
export function WebShowcase() {
  const f = useFloat(), router = useRouter();
  /** The vault opens when "nova" is typed on Home, so go Home and type it. */
  const openVault = () => { router.push("/"); setTimeout(() => { for (const k of "nova") window.dispatchEvent(new KeyboardEvent("keydown", { key: k, bubbles: true })); }, 500); };
  if (!IS_WEB) return null;
  return (
    <div className="relative flex items-center gap-2">
      <span className="hero-text hidden rounded-full border border-white/25 bg-black/30 px-2.5 py-1 text-[11px] font-semibold uppercase tracking-[.14em] text-white/90 2xl:inline">Web demo · sample data</span>
      <button className={`${btn} !border-accent`} aria-pressed={f.assistant} title="Open the floating assistant, the same one \u201cHey Nova\u201d shows" onClick={() => !f.assistant && f.toggle("assistant")}>✦ Ask AI</button>
      <button className={`${btn} ${f.guide ? "!border-accent" : ""}`} aria-pressed={f.guide} onClick={() => f.toggle("guide")}>▶ Guide</button>
      <button className={btn} title="Open the private vault (any passphrase works in the demo)" onClick={openVault}>🔐 Vault</button>
      <a className={btn} href={REPO} target="_blank" rel="noopener noreferrer">
        <svg viewBox="0 0 24 24" className="h-4 w-4" fill="currentColor" aria-hidden><path d="M12 .5a11.5 11.5 0 0 0-3.6 22.4c.6.1.8-.3.8-.6v-2c-3.2.7-3.9-1.5-3.9-1.5-.5-1.3-1.3-1.7-1.3-1.7-1-.7.1-.7.1-.7 1.2.1 1.8 1.2 1.8 1.2 1 1.8 2.8 1.3 3.4 1 .1-.8.4-1.3.7-1.6-2.6-.3-5.3-1.3-5.3-5.7 0-1.3.5-2.3 1.2-3.1-.1-.3-.5-1.5.1-3.1 0 0 1-.3 3.2 1.2a11 11 0 0 1 5.8 0c2.2-1.5 3.2-1.2 3.2-1.2.6 1.6.2 2.8.1 3.1.7.8 1.2 1.8 1.2 3.1 0 4.4-2.7 5.4-5.3 5.7.4.4.8 1.1.8 2.2v3.2c0 .3.2.7.8.6A11.5 11.5 0 0 0 12 .5z" /></svg>
        ★ Star on GitHub</a>
    </div>
  );
}
