"use client";
import { PathField } from "@/components/FolderPicker";
import { joinArgs, kind, problem, splitArgs } from "@/lib/workflowText";
import type { Project, Step } from "@/lib/types";
import { Label, inputCls } from "../ui";

type Props = { step: Step; index: number; total: number; projects: Project[]; onChange: (s: Step) => void; onMove: (d: -1 | 1) => void; onRemove: () => void };

export function StepCard({ step, index, total, projects, onChange, onMove, onRemove }: Props) {
  const k = kind(step.type);
  const warn = problem(step, projects);
  const set = (patch: Partial<Step>) => onChange({ ...step, ...patch });
  const num = (v: string) => (v === "" ? NaN : Number(v));
  const small = "!h-9 !w-24";

  return (
    <div className={`rounded-card border p-4 ${warn ? "border-amber-400/50 bg-amber-400/5" : "border-line bg-raised/30"}`}>
      <div className="flex items-center gap-3">
        <span className="grid h-7 w-7 shrink-0 place-items-center rounded-full bg-accent/25 text-[13px] font-bold">{index + 1}</span>
        <div className="flex-1"><div className="font-semibold">{k?.icon} {k?.title ?? step.type}</div><div className="text-[12px] text-muted">{k?.about}</div></div>
        <button disabled={index === 0} onClick={() => onMove(-1)} className="cursor-pointer rounded px-2 py-1 text-muted hover:bg-raised disabled:opacity-30" title="Move up">↑</button>
        <button disabled={index === total - 1} onClick={() => onMove(1)} className="cursor-pointer rounded px-2 py-1 text-muted hover:bg-raised disabled:opacity-30" title="Move down">↓</button>
        <button onClick={onRemove} className="cursor-pointer rounded px-2 py-1 text-danger hover:bg-danger/15" title="Remove this step">✕</button>
      </div>

      <div className="mt-3 grid gap-3 pl-10">
        {step.type === "open_url" && <Label text="Website address"><input className={inputCls} value={String(step.url ?? "")} onChange={(e) => set({ url: e.target.value })} placeholder="https://example.com" /></Label>}
        {step.type === "open_folder" && <Label text="Folder"><PathField value={String(step.path ?? "")} onChange={(v) => set({ path: v })} /></Label>}
        {step.type === "start_project" && (
          <Label text="Which project?">
            <select className={`${inputCls} !px-2`} value={String(step.project ?? "")} onChange={(e) => set({ project: e.target.value })}>
              <option value="">— choose a project —</option>
              {projects.map((p) => <option key={p.id} value={p.name}>{p.name}</option>)}
              {String(step.project ?? "") !== "" && !projects.some((p) => p.name === step.project) && <option value={String(step.project)}>{String(step.project)} (not found)</option>}
            </select></Label>
        )}
        {step.type === "wait" && <Label text="How many seconds?"><input type="number" min={0} max={3600} className={`${inputCls} ${small}`} value={Number.isNaN(step.seconds) ? "" : String(step.seconds ?? "")} onChange={(e) => set({ seconds: num(e.target.value) })} /></Label>}
        {step.type === "check_port" && (
          <div className="flex flex-wrap items-end gap-3">
            <Label text="Port number (the address number your app uses)"><input type="number" min={1} max={65535} className={`${inputCls} ${small}`} value={Number.isNaN(step.port) ? "" : String(step.port ?? "")} onChange={(e) => set({ port: num(e.target.value) })} /></Label>
            <Label text="Wait until it is"><select className={`${inputCls} !w-auto !px-2`} value={String(step.expect ?? "open")} onChange={(e) => set({ expect: e.target.value })}>
              <option value="open">running</option><option value="free">free (nothing using it)</option></select></Label>
            <Label text="Give up after (seconds)"><input type="number" min={0} max={300} className={`${inputCls} ${small}`} value={String(step.timeout ?? 15)} onChange={(e) => set({ timeout: num(e.target.value) })} /></Label>
          </div>
        )}
        {step.type === "create_note" && (<>
          <Label text="Note title"><input className={inputCls} value={String(step.title ?? "")} onChange={(e) => set({ title: e.target.value })} /></Label>
          <Label text="Note text (optional)"><textarea className="glass w-full resize-none rounded-btn p-3 text-ink focus:border-accent" rows={3} value={String(step.body ?? "")} onChange={(e) => set({ body: e.target.value })} /></Label>
        </>)}
        {step.type === "run_command" && (<>
          <Label text="Command"><input className={`${inputCls} font-mono`} defaultValue={joinArgs((step.args as string[]) ?? [])} onBlur={(e) => set({ args: splitArgs(e.target.value) })} placeholder="npm run build" /></Label>
          <Label text="Run it in this folder (optional)"><PathField value={String(step.cwd ?? "")} onChange={(v) => set({ cwd: v || undefined })} placeholder="Leave empty, or click Browse…" /></Label>
        </>)}

        <Label text="If this step doesn’t work…">
          <select className={`${inputCls} !w-auto !px-2`} value={step.continue_on_error ? "go" : "stop"} onChange={(e) => set({ continue_on_error: e.target.value === "go" ? true : undefined })}>
            <option value="stop">stop here and tell me</option><option value="go">carry on with the next step</option></select></Label>
        {warn && <p className="text-[13px] text-amber-400">⚠ {warn}</p>}
      </div>
    </div>
  );
}
