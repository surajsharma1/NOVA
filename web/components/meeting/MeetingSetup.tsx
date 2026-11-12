"use client";
import { useState } from "react";
import { Button } from "../Button";
import { Label, areaCls, inputCls } from "../ui";
import { AudioChips } from "./RecordingBar";
import { NotePicker } from "./NotePicker";
import type { AudioChoice } from "@/lib/types";

export type StartPayload = { title: string; agenda: string; context: string; noteIds: number[]; record: boolean; audio: AudioChoice };

export function MeetingSetup({ onStart, busy }: { onStart: (p: StartPayload) => void; busy: boolean }) {
  const [title, setTitle] = useState(""), [agenda, setAgenda] = useState(""), [context, setContext] = useState("");
  const [picked, setPicked] = useState<Set<number>>(new Set());
  const [record, setRecord] = useState(true);   // meetings are recorded unless you untick this
  const [audio, setAudio] = useState<AudioChoice>("none");
  const [more, setMore] = useState(false);

  const go = () => onStart({ title, agenda, context, noteIds: [...picked], record, audio });
  return (
    <div className="grid gap-4">
      <div className="flex gap-3">
        <input className={inputCls} placeholder="Meeting title — also names the note and the files" value={title}
          onChange={(e) => setTitle(e.target.value)} onKeyDown={(e) => e.key === "Enter" && !busy && go()} />
        <Button kind="primary" className="shrink-0" disabled={busy} onClick={go}>Start meeting</Button>
      </div>

      <button onClick={() => setMore(!more)} className="cursor-pointer text-left text-[13px] text-accent">{more ? "▾" : "▸"} Prepare (optional): agenda, context, notes to keep at hand</button>
      {more && (
        <div className="grid gap-3 rounded-btn bg-raised/40 p-3">
          <Label text="Agenda"><textarea className={areaCls} rows={3} value={agenda} onChange={(e) => setAgenda(e.target.value)} placeholder={"1. Status\n2. Risks\n3. Next steps"} /></Label>
          <Label text="Context / goals (also given to the AI assistant)"><textarea className={areaCls} rows={3} value={context} onChange={(e) => setContext(e.target.value)} placeholder="Who is on the call, what you want out of it, anything to avoid…" /></Label>
          <Label text={`Notes to keep at hand during the meeting (${picked.size} selected)`}>
            <NotePicker selected={picked} onToggle={(id, on) => setPicked((s) => { const n = new Set(s); if (on) n.add(id); else n.delete(id); return n; })} />
          </Label>
        </div>
      )}

      <label className="flex cursor-pointer items-center gap-2"><input type="checkbox" checked={record} onChange={(e) => setRecord(e.target.checked)} /> Record the screen and sound</label>
      {record && (
        <div className="grid gap-2 rounded-btn bg-raised/40 p-3">
          <AudioChips value={audio} onChange={setAudio} />
          <p className="text-[12px] text-muted">KDE will ask which screen or window to share. Saved to ~/Videos/Meeting as “Title date.webm”.</p>
        </div>
      )}
      <p className="text-[12px] text-muted/80">When you stop, NOVA automatically creates a note titled “{title.trim() || "Meeting …"}” and a Markdown file next to the recording — nothing to export.</p>
    </div>
  );
}
