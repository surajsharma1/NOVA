"use client";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { Assistant } from "@/components/Assistant";
import { Button } from "@/components/Button";
import { Confirm } from "@/components/Confirm";
import { MeetingSetup, type StartPayload } from "@/components/meeting/MeetingSetup";
import { PrepPanel } from "@/components/meeting/PrepPanel";
import { RecordingBar } from "@/components/meeting/RecordingBar";
import { Empty, Page, Tag, inputCls } from "@/components/ui";
import { api } from "@/lib/bridge";
import { mmss, useInterval } from "@/lib/hooks";
import { useNotify, useToast } from "@/lib/toast";
import type { MeetingNote, MeetingSession, MeetingState, Recording, StopResult } from "@/lib/types";

const IDLE: MeetingState = { state: "idle", sessionId: null, title: "", elapsed: 0 };
type Tab = "notes" | "prep";

function NoteList({ notes }: { notes: MeetingNote[] }) {
  return (
    <ul className="mt-3 grid gap-1.5">
      {notes.map((n) => (
        <li key={n.id} className="flex gap-3 rounded-btn bg-raised/50 px-3 py-2">
          <span className="font-mono text-accent">{mmss(n.offset)}</span><span className="flex-1">{n.text}</span>
        </li>
      ))}
    </ul>
  );
}

export default function MeetingPage() {
  const router = useRouter();
  const toast = useToast(), notify = useNotify();
  const [st, setSt] = useState<MeetingState>(IDLE);
  const [fetchedAt, setFetchedAt] = useState(Date.now());
  const [, tick] = useState(0);
  const [text, setText] = useState("");
  const [tab, setTab] = useState<Tab>("notes");
  const [notes, setNotes] = useState<MeetingNote[]>([]);
  const [past, setPast] = useState<MeetingSession[]>([]);
  const [open, setOpen] = useState<(MeetingSession & { recs: Recording[] }) | null>(null);
  const [del, setDel] = useState<MeetingSession | null>(null);
  const [saved, setSaved] = useState<StopResult & { title: string } | null>(null);
  const [starting, setStarting] = useState(false);

  const apply = useCallback((s: MeetingState) => { setSt(s); setFetchedAt(Date.now()); }, []);
  const loadPast = useCallback(() => api<MeetingSession[]>("meeting.sessions").then(setPast).catch(toast), [toast]);
  const loadNotes = useCallback((id: number | null) => {
    if (id === null) return setNotes([]);
    api<MeetingSession>("meeting.session", { id }).then((s) => setNotes([...(s.notes ?? [])].reverse())).catch(toast);
  }, [toast]);

  useEffect(() => {
    api<MeetingState>("meeting.state").then((s) => { apply(s); loadNotes(s.sessionId); }).catch(toast);
    void loadPast();
  }, [apply, loadNotes, loadPast, toast]);
  useInterval(() => tick((n) => n + 1), st.state === "running" ? 250 : null);

  // follow the floating pill: pausing/stopping/noting there must show up here too
  useInterval(async () => {
    try {
      const s = await api<MeetingState>("meeting.state");
      if (st.state !== "idle" && s.state === "idle") {          // stopped from the pill
        apply(IDLE); setNotes([]);
        const last = await api<(StopResult & { title: string }) | null>("meeting.lastStop");
        if (last) setSaved(last);
        await loadPast();
      } else if (s.state !== st.state || s.sessionId !== st.sessionId) { apply(s); loadNotes(s.sessionId); }
      else if (s.state !== "idle") loadNotes(s.sessionId);       // notes added from the pill
    } catch { /* transient */ }
  }, 2000);

  const elapsed = st.elapsed + (st.state === "running" ? (Date.now() - fetchedAt) / 1000 : 0);
  const act = async (method: string) => { try { return await api<MeetingState>(method); } catch (e) { toast(e); return null; } };

  const start = async (p: StartPayload) => {
    setStarting(true); setSaved(null);
    try {
      const s = await api<MeetingState>("meeting.start", { title: p.title, agenda: p.agenda, context: p.context, noteIds: p.noteIds });
      apply(s); loadNotes(s.sessionId); setTab("notes");
      if (p.record) await api("recording.start", { mode: "screen", audio: p.audio, title: s.title, sessionId: s.sessionId }).catch(toast);
    } catch (e) { toast(e); } finally { setStarting(false); }
  };
  const stop = async () => {
    const title = st.title;
    try {
      const r = await api<StopResult>("meeting.stop");
      apply(IDLE); setNotes([]); setSaved({ ...r, title });
      if (r.outputError) toast(new Error(r.outputError));
      await loadPast();
    } catch (e) { toast(e); }
  };
  const addNote = async () => {
    if (!text.trim()) return;
    try { await api("meeting.addNote", { text }); setText(""); loadNotes(st.sessionId); } catch (e) { toast(e); }
  };
  const view = async (s: MeetingSession) => {
    if (open?.id === s.id) return setOpen(null);
    try {
      const [full, recs] = await Promise.all([api<MeetingSession>("meeting.session", { id: s.id }), api<Recording[]>("recording.list", { sessionId: s.id })]);
      setOpen({ ...full, recs });
    } catch (e) { toast(e); }
  };
  const reexport = async (s: MeetingSession) => {
    try { await api("export.meeting", { id: s.id }); notify("Note and file updated"); await loadPast(); } catch (e) { toast(e); }
  };
  const remove = async () => {
    if (!del) return;
    try { await api("meeting.deleteSession", { id: del.id }); setDel(null); setOpen(null); await loadPast(); } catch (e) { toast(e); }
  };
  const recAction = async (method: string, r: Recording) => {
    try { await api(method, { id: r.id }); if (method === "recording.forget" && open) setOpen({ ...open, recs: open.recs.filter((x) => x.id !== r.id) }); } catch (e) { toast(e); }
  };
  const folder = () => api("export.openFolder").catch(toast);

  return (
    <Page title="Meeting Mode">
      {saved && (
        <section className="mb-4 max-w-3xl rounded-card border border-ok/40 bg-ok/10 p-4">
          <div className="font-semibold">Saved automatically</div>
          <p className="mt-1 text-[13px] text-muted">Note “{saved.title}” was added to Notes{saved.exportPath ? <> and written to <span className="select-all text-ink">{saved.exportPath}</span></> : ""}.</p>
          <div className="mt-2 flex gap-2">
            {saved.noteId && <Button className="!h-8 !px-3" onClick={() => router.push(`/notes/?id=${saved.noteId}`)}>Open note</Button>}
            <Button className="!h-8 !px-3" onClick={folder}>Show folder</Button>
            <Button className="!h-8 !px-3" onClick={() => setSaved(null)}>Dismiss</Button>
          </div>
        </section>
      )}

      <div className={st.state === "idle" ? "" : "grid items-start gap-4 lg:grid-cols-[minmax(0,5fr)_minmax(0,6fr)]"}>
      <section className={`glass rounded-card p-6 ${st.state === "idle" ? "max-w-3xl" : ""}`}>
        {st.state === "idle" ? <MeetingSetup onStart={start} busy={starting} /> : (
          <>
            <div className="flex items-center gap-3">
              <h2 className="flex-1 truncate text-[18px] font-semibold">{st.title}</h2>
              <Tag tone={st.state === "running" ? "ok" : "muted"}>{st.state}</Tag>
            </div>
            <div className="my-3 font-mono text-[52px] font-bold leading-none tracking-tight">{mmss(elapsed)}</div>
            <div className="flex flex-wrap gap-2">
              {st.state === "running"
                ? <Button onClick={async () => { const s = await act("meeting.pause"); if (s) apply(s); }}>Pause</Button>
                : <Button kind="primary" onClick={async () => { const s = await act("meeting.resume"); if (s) apply(s); }}>Resume</Button>}
              <Button kind="danger" onClick={stop}>Stop &amp; save</Button>
            </div>
            <div className="mt-4"><RecordingBar sessionId={st.sessionId!} title={st.title} /></div>

            <div className="mt-5 flex gap-1.5">
              {(["notes", "prep"] as Tab[]).map((t) => (
                <button key={t} onClick={() => setTab(t)} className={`cursor-pointer rounded-btn border px-4 py-1.5 capitalize transition-colors duration-150 ${tab === t ? "border-accent bg-accent/20" : "border-line hover:bg-raised"}`}>
                  {t === "prep" ? "Prep & notes at hand" : t}</button>
              ))}
            </div>
            <div className="mt-4">
              {tab === "notes" && (
                <>
                  <div className="flex gap-2">
                    <input className={inputCls} placeholder="Type a note and press Enter — it is stamped with the meeting time" value={text}
                      onChange={(e) => setText(e.target.value)} onKeyDown={(e) => e.key === "Enter" && addNote()} />
                    <Button onClick={addNote} className="shrink-0">Add note</Button>
                  </div>
                  <NoteList notes={notes} />
                </>
              )}
              {tab === "prep" && <PrepPanel sessionId={st.sessionId!} />}
            </div>
            <p className="mt-4 text-[11px] text-muted/70">The floating pill stays on top for quick notes. NOVA’s windows are hidden from screen sharing and recordings (Settings).</p>
          </>
        )}
      </section>
      {st.state !== "idle" && (   // the answers stay in view next to the timer; drag the bottom-right corner to make this any height
        <section aria-label="Answers" className="glass h-[72vh] min-h-[360px] resize-y overflow-auto rounded-card p-4"><Assistant /></section>
      )}
      </div>

      <h2 className="mb-3 mt-8 text-[18px] font-semibold">Past sessions</h2>
      <div className="grid max-w-3xl gap-2">
        {past.length === 0 && <Empty title="No saved meetings yet">Finished meetings are saved here.</Empty>}
        {past.map((s) => (
          <div key={s.id} className="glass rounded-card p-4">
            <div className="flex items-center gap-3">
              <button className="min-w-0 flex-1 cursor-pointer text-left" onClick={() => view(s)}>
                <span className="font-semibold">{s.title}</span>
                <span className="ml-3 text-[12px] text-muted">{new Date(s.startedAt).toLocaleString()}</span>
              </button>
              <Tag>{mmss(s.duration)}</Tag><Tag>{s.noteCount} notes</Tag>
              {s.noteId && <Button className="!h-8 !px-3" onClick={() => router.push(`/notes/?id=${s.noteId}`)}>Note</Button>}
              <Button className="!h-8 !px-3" onClick={() => reexport(s)} title="Rewrite the note and file from the saved data">Re-export</Button>
              <Button kind="danger" className="!h-8 !px-3" onClick={() => setDel(s)}>Delete</Button>
            </div>
            {open?.id === s.id && (
              <>
                {open.exportPath && <p className="mt-2 select-all text-[12px] text-muted">{open.exportPath}</p>}
                {open.recs.map((r) => (
                  <div key={r.id} className="mt-3 flex items-center gap-2 rounded-btn bg-raised/50 px-3 py-2">
                    <span className="flex-1 truncate text-[13px]">Recording · {r.audio === "none" ? "no audio" : r.audio}
                      {r.status === "ready" ? ` · ${mmss(r.duration)} · ${(r.size / 1048576).toFixed(1)} MB` : ` · ${r.status}${r.error ? `: ${r.error}` : ""}`}</span>
                    {r.status === "ready" && <><Button className="!h-8 !px-3" onClick={() => recAction("recording.open", r)}>Play</Button>
                      <Button className="!h-8 !px-3" onClick={() => recAction("recording.openFolder", r)}>Folder</Button></>}
                    <Button className="!h-8 !px-3" onClick={() => recAction("recording.forget", r)} title="Removes the list entry only; the file stays on disk">Remove from list</Button>
                  </div>
                ))}
                {open.notes?.length === 0 ? <p className="mt-3 text-muted">No notes were taken.</p> : <NoteList notes={open.notes ?? []} />}
              </>
            )}
          </div>
        ))}
      </div>
      <Confirm open={!!del} title="Delete this meeting?" message="The saved session is removed from NOVA. The note in Notes and the files in your recordings folder stay."
        onConfirm={remove} onCancel={() => setDel(null)} />
    </Page>
  );
}
