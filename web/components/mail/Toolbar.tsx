"use client";
import { Button } from "@/components/Button";
import type { MailAction, MailLabel, MailRow } from "@/lib/types";
import { LabelMenu } from "./LabelMenu";

const B = "!h-8 !px-3 !text-[12px]";

/** The action buttons for the open conversation or the multi-selection. What is offered depends on where the mail is (inbox, spam, trash…). */
export function Toolbar({ targets, folder, labels, onAct, onRelabel, onDeleteForever, rich }: {
  targets: MailRow[]; folder: string; labels: MailLabel[]; rich: boolean;
  onAct: (a: MailAction, rows: MailRow[]) => void; onRelabel: (rows: MailRow[], add: string[], remove: string[]) => void; onDeleteForever: (rows: MailRow[]) => void;
}) {
  if (!targets.length) return null;
  const allRead = targets.every((t) => !t.unread), allStarred = targets.every((t) => t.starred);
  const inTrash = folder === "TRASH", inSpam = folder === "SPAM", inbox = folder === "INBOX" || folder.startsWith("CATEGORY_");
  return (
    <div role="toolbar" aria-label="Message actions" className="flex flex-wrap items-center gap-1.5">
      {rich && !inTrash && !inbox && <Button className={B} onClick={() => onAct("unarchive", targets)}>Move to inbox</Button>}
      {rich && !inTrash && inbox && <Button className={B} onClick={() => onAct("archive", targets)} title="Archive (e)">Archive</Button>}
      {!inTrash && <Button className={B} onClick={() => onAct("trash", targets)} title="Move to trash (#)">Trash</Button>}
      {inTrash && <Button className={B} onClick={() => onAct("untrash", targets)}>Restore</Button>}
      {inTrash && rich && <Button kind="danger" className={B} onClick={() => onDeleteForever(targets)}>Delete forever</Button>}
      {rich && (inSpam ? <Button className={B} onClick={() => onAct("notSpam", targets)}>Not spam</Button> : !inTrash && <Button className={B} onClick={() => onAct("spam", targets)}>Report spam</Button>)}
      <Button className={B} onClick={() => onAct(allRead ? "unread" : "read", targets)}>{allRead ? "Mark unread" : "Mark read"}</Button>
      {rich && <Button className={B} aria-pressed={allStarred} onClick={() => onAct(allStarred ? "unstar" : "star", targets)} title="Star (s)">{allStarred ? "Unstar" : "Star"}</Button>}
      {rich && <Button className={B} onClick={() => onAct("important", targets)}>Mark important</Button>}
      {rich && <LabelMenu labels={labels} targets={targets} onApply={(add, remove) => onRelabel(targets, add, remove)} />}
    </div>
  );
}
