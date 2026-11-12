"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "@/lib/bridge";
import { useInterval } from "@/lib/hooks";
import type { Library, MusicState } from "@/lib/types";

const EMPTY: Library = { roots: [], tracks: [], scanning: false, indexed: 0, truncated: false, error: "" };

/** NOVA's own player lives in the backend, so music keeps playing while you move between pages. This hook only sends commands
 *  and reads the player's state (same shape as a system player's) plus the song library. */
export function useLocalPlayer() {
  const [lib, setLib] = useState<Library>(EMPTY);
  const [loaded, setLoaded] = useState(false);
  const [state, setState] = useState<MusicState>({ online: true, status: "Stopped" });
  const [fetchedAt, setFetchedAt] = useState(Date.now());
  const [error, setError] = useState("");
  const alive = useRef(true);
  useEffect(() => { alive.current = true; return () => { alive.current = false; }; }, []);

  const poll = useCallback(() => api<MusicState>("music.local.state").then((s) => { if (alive.current) { setState({ ...s, online: true }); setFetchedAt(Date.now()); } }).catch(() => {}), []);
  const refresh = useCallback(() => api<Library>("music.library.get").then((l) => { if (alive.current) { setLib(l); setLoaded(true); } return l; })
    .catch((e) => { setError(e.message); setLoaded(true); return EMPTY; }), []);
  useEffect(() => { void poll(); void refresh(); }, [poll, refresh]);
  useInterval(poll, 500);
  useInterval(refresh, lib.scanning ? 1500 : null);      // pick up songs/tags as the background scan finds them

  const act = useCallback((name: string, value?: unknown) => api("music.local.command", { name, value }).then(poll).catch((e) => setError(e.message)), [poll]);
  const play = useCallback((id: string) => act("Play", id), [act]);
  const edit = useCallback((method: string, path?: string) => api<Library>(method, path ? { path } : {}).then((l) => { setLib(l); setError(""); }).catch((e) => setError(e.message)), []);
  return { state, fetchedAt, act, play, lib, loaded, refresh, error: state.error || error, curId: state.id ?? "",
    addRoot: (path: string) => edit("music.library.addRoot", path), removeRoot: (path: string) => edit("music.library.removeRoot", path), rescan: () => edit("music.library.rescan") };
}
