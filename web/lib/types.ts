export type NoteItem = { id: number; title: string; pinned: boolean; preview: string; updatedAt: string };
export type Note = NoteItem & { body: string };

export type Project = {
  id: number; name: string; folder: string; editorCmd: string;
  terminalCmds: string[]; ports: number[]; pinned: boolean;
};
export type StartResult = { ok: boolean; steps: { what: string; ok: boolean; error?: string }[]; warnings: string[] };

export type DockerInfo = {
  status: "ok" | "missing" | "stopped" | "permission" | "error"; message: string;
  containers: { id: string; name: string; image: string; status: string; ports: string }[];
};

export type Step = { type: string; continue_on_error?: boolean; label?: string; [k: string]: unknown };
export type Workflow = { id: number; name: string; description: string; steps: Step[]; builtin: boolean };
export type LogLine = { t: string; step: number | null; level: "info" | "ok" | "warn" | "error"; message: string };
export type RunStatus = {
  runId: number; workflowId: number; name: string; total: number; log: LogLine[];
  status: "running" | "ok" | "partial" | "failed" | "stopped";
};

export type MeetingState = { state: "idle" | "running" | "paused"; sessionId: number | null; title: string; elapsed: number };
export type MeetingNote = { id: number; offset: number; text: string; wall?: number | null };
export type MeetingSession = {
  id: number; title: string; startedAt: string; duration: number; noteCount?: number; notes?: MeetingNote[];
  noteId?: number | null; exportPath?: string; agenda?: string; context?: string;
};

export type AppSettings = { editor_cmd: string; terminal_cmd: string; start_in_tray: boolean; launcher: string; stealth: boolean; recordings_dir: string; recordings_dir_custom: boolean; mic_source: string };

export type RecState = { status: "idle" | "starting" | "recording" | "finishing" | "failed"; recordingId: number | null; message: string };
export type Recording = {
  id: number; sessionId: number | null; title: string; mode: "screen" | "window"; audio: string;
  path: string; startedWall: number; duration: number; size: number; error: string;
  status: "starting" | "recording" | "finishing" | "ready" | "failed";
};
export type AudioChoice = "none" | "mic" | "system" | "both";

export type VaultState = "locked" | "unlocking" | "unlocked" | "locking" | "error";
export type VaultKind = "nova" | "cryfs";
export type VaultStatus = { id: string; name: string; kind: VaultKind; installed: boolean; exists: boolean; mounted: boolean; waitSeconds: number; state: VaultState; error: string; notice: string; vault: string; mount: string; installHint?: string };
export type VaultItem = { name: string; dir: boolean; size: number; mtime: number; kind: "folder" | "image" | "text" | "other" };
export type VaultListing = { path: string; parent: string | null; items: VaultItem[]; truncated: boolean; total: number };
export type VaultPreview = { name: string; size: number; mtime?: number; kind: "text" | "image" | "none"; text?: string; dataUrl?: string; truncated?: boolean; reason?: string };
export type VaultImportResult = VaultListing & { added: number; skipped: number; errors: string[] };
export type VaultExportResult = { exported: number; errors: string[]; folder: string };

export type MusicState = {
  online: boolean; bus?: string; status?: "Playing" | "Paused" | "Stopped"; title?: string; artist?: string; album?: string;
  length?: number; position?: number; volume?: number; shuffle?: boolean; loop?: "None" | "Track" | "Playlist";
  artKey?: string; canSeek?: boolean; canShuffle?: boolean; canLoop?: boolean; id?: string; error?: string;
};
export type MusicPrefs = {
  style: "bars" | "wave" | "orb" | "rings" | "vinyl"; barCount: number; sensitivity: number; smoothing: number;
  colorMode: "art" | "accent" | "custom"; customColor: string; mirror: boolean; glow: boolean; showArt: boolean; reactive: boolean;
};
export type Spectrum = { active: boolean; levels: number[]; error: string };

export type Disk = { mount: string; total: number; used: number; free: number; percent: number; level: "ok" | "warn" | "high" | "critical" };
export type CleanItem = { id: string; label: string; hint: string; root: boolean; risky: boolean; riskNote: string };
export type StorageJob = {
  jobId: number; kind: "scan" | "clean"; dry: boolean; status: "running" | "ok" | "failed" | "stopped"; freed: number;
  log: { t: string; level: "info" | "ok" | "warn" | "error"; message: string }[]; total: number;
  result: {
    sizes?: Record<string, number | null>; rootSizes?: Record<string, number | { Type: string; Reclaimable: string }[]>;
    rootNotes?: Record<string, string>; health?: StorageHealth; autoremove?: string[];
  };
};
export type StorageHealth = {
  btrfs: { size?: number; used?: number; free?: number; unallocated?: number }; deviceErrors: number | null; scrub: string;
  smart: { device: string; passed: boolean }[];
};
export type FileRow = { name: string; path: string; size: number; isDir: boolean };
export type BrowseResult = { path: string; parent: string | null; total: number; entries: FileRow[]; more: number };
export type LargestResult = { path: string; complete: boolean; files: { size: number; path: string }[] };
export type DeleteResult = { done: string[]; failed: { path: string; reason: string }[]; freed: number };
export type AnswerPrefs = { auto: boolean; speed: "instant" | "fast" | "normal"; length: "brief" | "detailed"; fontSize: number };
export type BluetoothStatus = {
  player: boolean; devices: { name: string; icon: string }[]; proxy: { available: boolean; active: boolean; enabled: boolean };
};

export type MeetingPrep = { agenda: string; context: string; notes: { id: number; title: string; body: string }[] };
export type StopResult = { sessionId: number; duration: number; noteId?: number; exportPath?: string; outputError?: string };

export type ProviderInfo = {
  id: string; name: string; keyUrl: string; hasKey: boolean; override: string; auto: string; modelCount: number; model: string; sttAuto: string;
};
export type ModelInfo = { id: string; free: boolean };
export type ModelList = { models: ModelInfo[]; auto: string; override: string; effective: string };
export type AiConfig = {
  provider: string; models: Record<string, string>; customBase: string; fallback: boolean;
  stt: { provider: string; model: string; language: string }; saveToNotes: boolean; saveTranscript: boolean;
};
export type ProvidersResp = { providers: ProviderInfo[]; config: AiConfig; keyStore: string; note?: string };
export type AiJob = { status: "running" | "done" | "failed" | "stopped"; text: string; error: string; provider: string; model: string };
export type ChatMsg = { role: "user" | "assistant"; content: string; meta?: string; error?: boolean };
export type TranscriptLine = { t: string; speaker: "Them" | "Me"; text: string; question?: boolean };
export type ListenState = { listening: Record<string, boolean>; error: string; total: number; level?: number; heardAgo?: number | null; speaking?: boolean; vad?: "silero" | "basic" };

export type DContainer = {
  id: string; name: string; image: string; state: string; status: string; ports: string; health: string;
  project: string; service: string; configFiles?: string[]; created: string; ranFor: string;
};
export type DImage = { id: string; repo: string; tag: string; size: string; created: string; usedBy: number; dangling: boolean };
export type DUsage = { type: string; total: string; active: string; size: string; reclaimable: string };
export type DService = { project: string; service: string; state: string; containers: string[]; declared: boolean };
export type DOverview = { status: string; message: string; containers: DContainer[]; images: DImage[]; usage: DUsage[]; services?: DService[] };
export type DStat = { cpu: number; memPct: number; mem: string; net: string; block: string; pids: string };
export type DDetails = {
  name: string; image: string; created: string; command: string; workdir: string; state: string; startedAt: string; exitCode: number;
  health: string; restartPolicy: string; restarts: number; ports: { container: string; host: string }[];
  networks: { name: string; ip: string }[]; mounts: { type: string; source: string; target: string; rw: boolean }[]; envNames: string[];
};

export type Recipe = { id: string; name: string; icon: string; about: string; needs: string; steps: Step[] };

export type LibTrack = { id: string; title: string; artist: string; album: string; length: number; folder: string; root: string; ext: string };
export type Library = { roots: string[]; tracks: LibTrack[]; scanning: boolean; indexed: number; truncated: boolean; error: string };
