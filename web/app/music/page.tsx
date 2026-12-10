"use client";
import { Range } from "@/components/Range";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { MusicRecordWall } from "@/components/MusicRecordWall";
import { Button } from "@/components/Button";
import { Visualizer } from "@/components/Visualizer";
import { FolderPicker } from "@/components/FolderPicker";
import { LibraryList } from "@/components/music/LibraryList";
import { useLocalPlayer } from "@/components/music/useLocalPlayer";
import { useBluetooth } from "@/components/music/useBluetooth";
import { Empty, Label, Page, Tag, chip } from "@/components/ui";
import { api } from "@/lib/bridge";
import { mmss, useInterval } from "@/lib/hooks";
import { useToast } from "@/lib/toast";
import type { MusicPrefs, MusicState, Spectrum } from "@/lib/types";

const STYLES: [MusicPrefs["style"], string][] = [["bars", "Bars"], ["wave", "Wave"], ["orb", "Orb"], ["rings", "Rings"], ["vinyl", "Vinyl"]];
const DEFAULTS: MusicPrefs = { style: "bars", barCount: 48, sensitivity: 1, smoothing: 0.7, colorMode: "art", customColor: "#7C5CFF", mirror: true, glow: true, showArt: true, reactive: true };

/** Average colour of the more saturated pixels, lifted so it glows on a dark background. */
function dominant(dataUrl: string): Promise<string> {
  return new Promise((resolve) => {
    const i = new Image();
    i.onload = () => {
      const c = document.createElement("canvas");
      c.width = c.height = 24;
      const g = c.getContext("2d")!;
      g.drawImage(i, 0, 0, 24, 24);
      const d = g.getImageData(0, 0, 24, 24).data;
      let r = 0, gr = 0, b = 0, w = 0;
      for (let p = 0; p < d.length; p += 4) {
        const mx = Math.max(d[p], d[p + 1], d[p + 2]), mn = Math.min(d[p], d[p + 1], d[p + 2]);
        const wt = 0.05 + (mx - mn) / 255;
        r += d[p] * wt; gr += d[p + 1] * wt; b += d[p + 2] * wt; w += wt;
      }
      const lift = (v: number) => Math.min(255, Math.round((v / w) * 1.15 + 30));
      resolve(`rgb(${lift(r)},${lift(gr)},${lift(b)})`);
    };
    i.onerror = () => resolve("#7C5CFF");
    i.src = dataUrl;
  });
}

export default function MusicPage() {
  const toast = useToast();
  const [allOut, setAllOut] = useState(false);
  useEffect(() => { api<{ value: boolean }>("music.allOutputs.get").then((r) => setAllOut(r.value)).catch(() => {}); }, []);
  const [st, setSt] = useState<MusicState>({ online: false });
  const [fetchedAt, setFetchedAt] = useState(Date.now());
  const [, tick] = useState(0);
  const [prefs, setPrefs] = useState<MusicPrefs>(DEFAULTS);
  const [art, setArt] = useState<string | null>(null);
  const [artColor, setArtColor] = useState("#7C5CFF");
  const [real, setReal] = useState(false);
  const [note, setNote] = useState("");
  const [panel, setPanel] = useState(false);   // customization opens from the gear button
  const levels = useRef<number[]>(new Array(64).fill(0));
  const artKey = useRef("");
  const saveT = useRef<ReturnType<typeof setTimeout> | null>(null);

  const poll = useCallback(async () => {
    try {
      const s = await api<MusicState>("music.state");
      setSt(s); setFetchedAt(Date.now());
      if (s.online && s.artKey !== artKey.current) {
        artKey.current = s.artKey ?? "";
        const { dataUrl } = await api<{ dataUrl: string | null }>("music.art");
        setArt(dataUrl);
        setArtColor(dataUrl ? await dominant(dataUrl) : "#7C5CFF");
      }
    } catch { setSt({ online: false }); }   // transient bus errors just show "offline"; no toast spam
  }, []);

  type Player = { bus: string; name: string; status: string; selected: boolean };
  const [players, setPlayers] = useState<Player[]>([]);
  const [installed, setInstalled] = useState<{ id: string; name: string }[]>([]);
  useEffect(() => { if (!st.online) api<{ id: string; name: string }[]>("music.installed").then(setInstalled).catch(() => setInstalled([])); }, [st.online]);
  const loadPlayers = useCallback(() => { api<Player[]>("music.players").then(setPlayers).catch(() => {}); }, []);

  useEffect(() => {
    api<MusicPrefs>("music.prefs.get").then(setPrefs).catch(toast);
    void poll(); loadPlayers();
  }, [poll, loadPlayers, toast]);
  useInterval(loadPlayers, 3000);
  useInterval(poll, 1000);
  useInterval(() => tick((n) => n + 1), st.status === "Playing" ? 250 : null);

  const cmd = (name: string, value?: unknown) => api("music.command", { name, value }).then(poll).catch(toast);
  const [mode, setMode] = useState<"system" | "folder">("system");
  const [pick, setPick] = useState(false);
  const local = useLocalPlayer();
  const bluetooth = useBluetooth().status?.devices ?? [];
  const folder = mode === "folder";
  // Cover of the song NOVA is playing itself (the system-player cover comes from the player, see poll())
  const [lart, setLart] = useState<string | null>(null);
  const [lcolor, setLcolor] = useState("#7C5CFF");
  const lid = local.curId;
  useEffect(() => {
    let off = false;
    if (!lid) { setLart(null); return; }
    api<{ dataUrl: string | null }>("music.library.art", { id: lid }).then(async ({ dataUrl }) => {
      if (off) return;
      setLart(dataUrl); setLcolor(dataUrl ? await dominant(dataUrl) : "#7C5CFF");
    }).catch(() => { if (!off) setLart(null); });
    return () => { off = true; };
  }, [lid]);
  // Open on "My folder" when NOVA is already playing a song (e.g. you come back to this page), or when no other player is running
  const picked = useRef(false);
  useEffect(() => {
    if (picked.current || !local.loaded) return;
    if (["Playing", "Paused"].includes(local.state.status ?? "") || (!st.online && local.lib.tracks.length > 0)) { picked.current = true; setMode("folder"); }
  }, [local.loaded, local.state.status, local.lib.tracks.length, st.online]);
  const shownArt = folder ? lart : art;
  const v = folder ? local.state : st;
  const run = folder ? local.act : cmd;
  const shelfItems = useMemo(() => local.lib.tracks.map((t) => ({ key: t.id, id: t.id, title: t.title, artist: t.artist })), [local.lib.tracks]);
  // system players often give no cover: borrow the one from the same song in the user's folder
  const libArt = (() => { if (folder || shownArt || !st.title) return null; const n = st.title.toLowerCase().trim(); const m = local.lib.tracks.find((t) => t.title.toLowerCase().trim() === n); return m ? `nova://art/${m.id}` : null; })();
  const cover = shownArt ?? libArt ?? "";
  const playing = v.online && v.status === "Playing";
  useInterval(async () => {
    try {
      const s = await api<Spectrum>("music.spectrum");
      levels.current = s.levels; setReal(s.active); setNote(s.error);
    } catch { setReal(false); }
  }, playing && prefs.reactive ? 70 : null);

  const update = (patch: Partial<MusicPrefs>) => {
    const next = { ...prefs, ...patch };
    setPrefs(next);
    if (saveT.current) clearTimeout(saveT.current);
    saveT.current = setTimeout(() => api("music.prefs.set", { prefs: next }).catch(toast), 400);
  };

  const pos = Math.min(v.length || 0, (v.position ?? 0) + (playing ? (Date.now() - (folder ? local.fetchedAt : fetchedAt)) / 1000 : 0));
  const color = prefs.colorMode === "art" ? (folder ? lcolor : artColor) : prefs.colorMode === "custom" ? prefs.customColor : "#7C5CFF";

  return (
    <Page title="Music" fit actions={<>
      <div className="flex gap-1.5" role="group" aria-label="Music source">
        {([["system", "Players"], ["folder", "My folder"]] as const).map(([m, l]) => (
          <button key={m} aria-pressed={mode === m} onClick={() => setMode(m)}
            className={chip(mode === m)}>{l}</button>))}
      </div>
      {!folder && players.length > 1 && (
        <div className="flex gap-1.5" role="group" aria-label="Music player">
          {players.map((p) => (
            <button key={p.bus} aria-pressed={p.selected} onClick={() => api("music.selectPlayer", { bus: p.bus }).then(() => { void poll(); loadPlayers(); }).catch(toast)}
              className={chip(p.selected)}>{p.name}</button>
          ))}
        </div>
      )}
      <button onClick={() => { const next = !allOut; setAllOut(next); api("music.allOutputs.set", { value: next }).catch((e) => { setAllOut(!next); toast(e); }); }}
        aria-pressed={allOut} title="Send sound to every connected output at once (built-in speakers, Bluetooth, USB, HDMI)"
        className={chip(allOut)}>All outputs</button>
      {bluetooth.length > 0 && <Tag tone="accent">🎧 {bluetooth.map((d) => d.name).join(", ")}</Tag>}
      <Tag tone={playing ? "ok" : "muted"}>{!v.online ? "No player" : v.status}</Tag>
      {v.online && (
        <button onClick={() => setPanel(!panel)} aria-pressed={panel} aria-label="Customize the visualizer" title="Customize"
          className={`metal-lite grid h-9 w-9 cursor-pointer place-items-center rounded-full ${panel ? "!border-accent" : ""}`}>
          <svg viewBox="0 0 24 24" className="h-[18px] w-[18px]" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden>
            <circle cx="12" cy="12" r="3" /><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z" /></svg>
        </button>
      )}</>}>
      {!v.online ? (
        <Empty title="No music player is running" action={<>
          <Button kind="primary" onClick={() => setMode("folder")}>Play a music folder in NOVA</Button>
          {installed.map((p) => <Button key={p.id} onClick={() => api("music.openPlayer", { id: p.id }).catch(toast)}>Open {p.name}</Button>)}</>}>
          Play from a folder right here, open a player, or play from Spotify or a browser tab. NOVA shows whatever is playing with a live visualizer.
        </Empty>
      ) : folder && !local.loaded ? (
        <Empty>Loading…</Empty>
      ) : folder && local.lib.roots.length === 0 ? (
        <Empty title="Choose your music folder" action={<Button kind="primary" onClick={() => setPick(true)}>Choose folder…</Button>}>
          NOVA plays the songs in it (and everything inside it) itself — no other player needed. You can add more folders in Settings.
          {local.error && <span className="mt-2 block text-danger">{local.error}</span>}</Empty>
      ) : folder && local.lib.tracks.length === 0 && local.lib.error ? (
        <Empty tone="error" title="Can’t open your music folder" action={<Button kind="primary" onClick={() => setPick(true)}>Add another folder…</Button>}>{local.lib.error}</Empty>
      ) : (
        <div className="flex h-full w-full flex-col gap-3">
        <div className={`grid min-h-0 flex-1 gap-4 ${folder ? (panel ? "grid-cols-[300px_1fr_260px]" : "grid-cols-[300px_1fr]") : panel ? "grid-cols-[1fr_260px]" : "grid-cols-1"}`}>
          {folder && <LibraryList lib={local.lib} curId={local.curId} onPlay={(id) => void local.play(id)} onRescan={() => void local.rescan()} />}
          <section className="glass flex min-h-0 flex-col overflow-y-auto rounded-card">
            <div className="relative shrink-0">
              <div className="pointer-events-none absolute inset-0 opacity-40"><Visualizer levels={levels} real={real} playing={playing} prefs={prefs} color={color} art={null} /></div>
              <MusicRecordWall art={cover} playing={playing} items={folder ? shelfItems : undefined} curKey={local.curId}
                track={v.title ? { key: folder ? local.curId : `${v.title}|${v.artist}|${v.album}`, title: v.title, artist: v.artist ?? "", art: cover } : null}
                onPlayItem={(it) => it.id && void local.play(it.id)} onNext={() => run("Next")} onPrev={() => run("Previous")} />
            </div>
            <div className="shrink-0 p-4">
              <div className="mt-3 flex items-center gap-3">
                <span className="w-12 text-right font-mono text-[12px] text-muted">{mmss(pos)}</span>
                <Range min={0} max={Math.max(1, v.length ?? 1)} step={1} value={pos} disabled={!v.canSeek}
                  onChange={(e) => run("SetPosition", Number(e.target.value))} className="flex-1 accent-accent" style={{ accentColor: color }} />
                <span className="w-12 font-mono text-[12px] text-muted">{mmss(v.length ?? 0)}</span>
              </div>
              <div className="mt-3 flex flex-wrap items-center gap-2">
                <Button disabled={v.canShuffle === false} title={v.canShuffle === false ? "This player can’t shuffle from here" : undefined} onClick={() => run("Shuffle", !v.shuffle)} className={v.shuffle ? "!border-accent" : ""}>Shuffle{v.shuffle ? ": on" : ""}</Button>
                <Button onClick={() => run("Previous")}>Prev</Button>
                <Button kind="primary" onClick={() => run("PlayPause")} className="w-24">{playing ? "Pause" : "Play"}</Button>
                <Button onClick={() => run("Next")}>Next</Button>
                <Button disabled={v.canLoop === false} onClick={() => run("Loop", v.loop === "None" ? "Playlist" : v.loop === "Playlist" ? "Track" : "None")}>
                  Repeat: {v.loop ?? "None"}
                </Button>
                <label className="ml-auto flex items-center gap-2 text-[12px] text-muted">Vol
                  <Range min={0} max={1} step={0.02} value={v.volume ?? 1} onChange={(e) => run("Volume", Number(e.target.value))} className="w-28" style={{ accentColor: color }} />
                </label>
              </div>
              {folder && local.error && <p className="mt-3 text-[13px] text-danger">{local.error}</p>}
              {prefs.reactive && playing && !real && <p className="mt-3 text-[12px] text-muted/80">{note || "Starting audio capture…"} Showing a simulated animation meanwhile.</p>}
            </div>
          </section>

          {panel && <aside className="glass min-h-0 overflow-y-auto rounded-card p-4">
            <div className="font-semibold">Customize</div>
            {(

              <div className="mt-3 grid gap-3">
                <Label text="Visualizer style">
                  <div className="flex flex-wrap gap-1.5">
                    {STYLES.map(([v, l]) => (
                      <button key={v} onClick={() => update({ style: v })} aria-pressed={prefs.style === v}
                        className={chip(prefs.style === v)}>{l}</button>
                    ))}
                  </div>
                </Label>
                <Label text={`Bars / density: ${prefs.barCount}`}><Range min={8} max={64} step={1} value={prefs.barCount} onChange={(e) => update({ barCount: Number(e.target.value) })} className="w-full" /></Label>
                <Label text={`Sensitivity: ${prefs.sensitivity.toFixed(1)}×`}><Range min={0.2} max={3} step={0.1} value={prefs.sensitivity} onChange={(e) => update({ sensitivity: Number(e.target.value) })} className="w-full" /></Label>
                <Label text={`Smoothing: ${Math.round(prefs.smoothing * 100)}%`}><Range min={0} max={0.95} step={0.05} value={prefs.smoothing} onChange={(e) => update({ smoothing: Number(e.target.value) })} className="w-full" /></Label>
                <Label text="Colour">
                  <div className="flex items-center gap-2">
                    <select value={prefs.colorMode} onChange={(e) => update({ colorMode: e.target.value as MusicPrefs["colorMode"] })} className="glass h-9 flex-1 rounded-btn px-2 text-ink">
                      <option value="art">From album art</option><option value="accent">NOVA accent</option><option value="custom">Custom</option>
                    </select>
                    {prefs.colorMode === "custom" && <input type="color" value={prefs.customColor} onChange={(e) => update({ customColor: e.target.value })} className="h-9 w-9 cursor-pointer rounded bg-transparent" />}
                  </div>
                </Label>
                {([["glow", "Glow"], ["mirror", "Mirror"], ["showArt", "Show album art"], ["reactive", "React to real audio"]] as const).map(([k, l]) => (
                  <label key={k} className="flex cursor-pointer items-center gap-2"><input type="checkbox" checked={prefs[k]} onChange={(e) => update({ [k]: e.target.checked })} />{l}</label>
                ))}
                <Button onClick={() => update(DEFAULTS)}>Reset</Button>
              </div>
            )}
          </aside>}
        </div>
        </div>
      )}
      <FolderPicker open={pick} title="Choose your music folder" onClose={() => setPick(false)} onPick={(p) => { setPick(false); void local.addRoot(p); }} />
    </Page>
  );
}
