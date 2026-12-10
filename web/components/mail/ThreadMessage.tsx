"use client";
import { useState } from "react";
import { Button } from "@/components/Button";
import { useToast } from "@/lib/toast";
import type { MailMessage, MailProvider } from "@/lib/types";
import { mail } from "./api";
import { Attachments } from "./Attachments";
import { fullDate, nameOf, when } from "./format";
import { MessageBody } from "./MessageBody";

type Props = {
  provider: MailProvider; m: MailMessage; open: boolean; onToggle: () => void; onChange: (m: MailMessage) => void;
  onReply: (m: MailMessage, mode: "reply" | "reply_all" | "forward") => void; onMailto: (address: string) => void; rich: boolean;
};

function Headers({ m }: { m: MailMessage }) {
  const rows: [string, string][] = [["From", m.from], ["To", m.to], ["Cc", m.cc], ["Bcc", m.bcc], ["Reply-To", m.replyTo], ["Date", m.date ? fullDate(m.date) : ""]];
  return (
    <dl className="mt-2 grid grid-cols-[64px_1fr] gap-x-3 gap-y-0.5 text-[12px]">
      {rows.filter(([, v]) => v).map(([k, v]) => (<div key={k} className="contents"><dt className="text-muted">{k}</dt><dd className="break-words">{v}</dd></div>))}
    </dl>
  );
}

/** One message in a conversation: collapsed to a line, or expanded with headers, body, attachments and reply actions. */
export function ThreadMessage({ provider, m, open, onToggle, onChange, onReply, onMailto, rich }: Props) {
  const toast = useToast();
  const [loading, setLoading] = useState(false);
  const loadImages = async () => {
    setLoading(true);
    try { onChange(await mail.message(provider, m.id, true)); } catch (e) { toast(e); } finally { setLoading(false); }
  };
  const unsub = m.unsubscribe.url || m.unsubscribe.mailto;

  return (
    <li className={`glass rounded-card ${m.unread ? "border-accent/40" : ""}`}>
      <button onClick={onToggle} aria-expanded={open} className="flex w-full items-center gap-3 rounded-card px-4 py-3 text-left hover:bg-white/[0.05]">
        <span className={`min-w-0 flex-1 truncate ${m.unread ? "font-semibold" : ""}`}>{nameOf(m.from)}{!open && <span className="ml-3 font-normal text-muted">{m.snippet}</span>}</span>
        <span className="shrink-0 text-[11px] text-muted">{when(m.date)}</span>
      </button>
      {open && (
        <div className="px-4 pb-4">
          <Headers m={m} />
          {rich && unsub && (
            <p className="mt-2 text-[12px] text-muted">
              Mailing list.{" "}
              <button className="text-accent underline" onClick={() => (m.unsubscribe.url ? void mail.openLink(m.unsubscribe.url).catch(toast) : onMailto(m.unsubscribe.mailto.slice(7).split("?")[0]))}>Unsubscribe</button>
              <span> opens in your browser.</span>
            </p>
          )}
          {m.blockedImages > 0 && (
            <div className="mt-3 flex items-center gap-3 rounded-btn bg-white/[0.06] px-3 py-2 text-[12px]">
              <span className="text-muted">Images are hidden to protect your privacy ({m.blockedImages}).</span>
              <Button className="!h-7 !px-3 !text-[12px]" disabled={loading} onClick={() => void loadImages()}>{loading ? "Loading…" : "Load images"}</Button>
            </div>
          )}
          <div className="mt-3"><MessageBody html={m.html} text={m.text || m.snippet} onMailto={onMailto} /></div>
          <Attachments provider={provider} messageId={m.id} items={m.attachments} />
          <div className="mt-4 flex flex-wrap gap-2">
            <Button className="!h-8 !px-4 !text-[12px]" onClick={() => onReply(m, "reply")}>Reply</Button>
            {rich && <Button className="!h-8 !px-4 !text-[12px]" onClick={() => onReply(m, "reply_all")}>Reply all</Button>}
            {rich && <Button className="!h-8 !px-4 !text-[12px]" onClick={() => onReply(m, "forward")}>Forward</Button>}
          </div>
        </div>
      )}
    </li>
  );
}
