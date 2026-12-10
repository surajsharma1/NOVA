"use client";
import { useCallback, useRef } from "react";
import { useToast } from "@/lib/toast";
import { mail } from "./api";

const URL_RE = /(https?:\/\/[^\s<>"')]+)/g;

/** Plain text with its web addresses made clickable (they open in the user's real browser). */
function Linkified({ text, onLink }: { text: string; onLink: (url: string) => void }) {
  return (
    <>
      {text.split(URL_RE).map((part, i) => (i % 2 ? <a key={i} href="#" className="text-accent underline" onClick={(e) => { e.preventDefault(); onLink(part); }}>{part}</a> : part))}
    </>
  );
}

/** A message body. HTML is already sanitised by the engine and is shown in a frame with NO scripts and a CSP that blocks the network; clicks on links are
 *  intercepted here and handed to the real browser, so nothing in a message can navigate NOVA. */
export function MessageBody({ html, text, onMailto }: { html: string; text: string; onMailto: (address: string) => void }) {
  const toast = useToast();
  const frame = useRef<HTMLIFrameElement>(null);
  const open = useCallback((url: string) => {
    if (url.startsWith("mailto:")) onMailto(url.slice(7).split("?")[0]);
    else void mail.openLink(url).catch(toast);
  }, [onMailto, toast]);

  const attach = useCallback(() => {
    const doc = frame.current?.contentDocument;
    if (!doc || !frame.current) return;
    const fit = () => { if (frame.current && doc.documentElement) frame.current.style.height = `${Math.min(doc.documentElement.scrollHeight + 4, 20000)}px`; };
    fit();
    doc.addEventListener("click", (e) => {
      const a = (e.target as Element | null)?.closest("a");
      if (!a) return;
      e.preventDefault();
      const url = a.getAttribute("data-href");
      if (url) open(url);
    });
    setTimeout(fit, 250); setTimeout(fit, 1500);                 // images and fonts settle after the first layout
  }, [open]);

  if (html) {
    return <iframe ref={frame} title="Message content" sandbox="allow-same-origin" srcDoc={html} onLoad={attach} className="block w-full rounded-btn bg-white" style={{ height: 160, border: 0 }} />;
  }
  return <pre className="whitespace-pre-wrap break-words font-sans leading-relaxed"><Linkified text={text} onLink={open} /></pre>;
}
