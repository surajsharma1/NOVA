// Persisted app settings, shared by the settings page and the voice / microphone panels.
import { fail, get, put } from "../../store";
import type { AppSettings } from "@/lib/types";

const KEY = "sys.settings";
export const VOICES: Readonly<Record<number, string>> = { 0: "alloy", 1: "aoede", 2: "bella", 3: "heart", 4: "jessica", 5: "kore", 6: "nicole", 7: "nova", 8: "river", 9: "sarah", 10: "sky", 20: "alice", 21: "emma", 22: "isabella", 23: "lily" };
const seed = (): AppSettings => ({
  editor_cmd: "code", terminal_cmd: "konsole", start_in_tray: false, launcher: "/home/user/.local/share/applications/nova.desktop", stealth: true, recordings_dir: "/home/user/Videos/NOVA",
  recordings_dir_custom: false, mic_source: "", speech_languages: "en,hi", owner_voice_only: false, voice_language: "en", voice_speaker: 3, performance: "full", theme_source: "nova",
  assistant_brain: "nova", assistant_cloud: true, listen_always: false,
});

export const readSettings = (): AppSettings => get<AppSettings>(KEY, seed);
export const writeSettings = (change: Partial<AppSettings>): AppSettings => put(KEY, { ...readSettings(), ...change });

const asBool = (v: unknown) => { if (typeof v !== "boolean") throw fail("Expected true or false."); return v; };
const asText = (v: unknown, max = 200) => { if (typeof v !== "string") throw fail("Expected text."); const t = v.trim(); if (t.length > max) throw fail("That value is too long."); return t; };
const oneOf = <T extends string>(v: unknown, allowed: readonly T[], msg: string): T => { if (!allowed.includes(v as T)) throw fail(msg); return v as T; };

export function setSetting(p: { key?: string; value?: unknown }): AppSettings {
  const { key, value } = p;
  switch (key) {
    case "start_in_tray": case "stealth": case "assistant_cloud": case "listen_always": return writeSettings({ [key]: asBool(value) });
    case "owner_voice_only": {
      const on = asBool(value);
      if (on && !get<boolean>("sys.voice.enrolled", () => false)) throw fail("Record your voice first");
      return writeSettings({ owner_voice_only: on });
    }
    case "recordings_dir": { const dir = asText(value); return writeSettings({ recordings_dir: dir || "/home/user/Videos/NOVA", recordings_dir_custom: !!dir }); }
    case "mic_source": return writeSettings({ mic_source: asText(value) });
    case "editor_cmd": case "terminal_cmd": return writeSettings({ [key]: asText(value) });
    case "speech_languages": return writeSettings({ speech_languages: oneOf(value, ["en,hi", "en", "hi"] as const, "Choose English, Hindi or both") });
    case "voice_language": return writeSettings({ voice_language: oneOf(value, ["en", "hi"] as const, "Nova speaks English or Hindi only") });
    case "performance": return writeSettings({ performance: oneOf(value, ["full", "efficient"] as const, "Unknown performance mode") });
    case "theme_source": return writeSettings({ theme_source: oneOf(value, ["system", "nova"] as const, "Unknown colour source") });
    case "assistant_brain": return writeSettings({ assistant_brain: oneOf(value, ["nova", "provider"] as const, "Unknown assistant brain") });
    case "voice_speaker": { const n = Number(value); if (!Number.isInteger(n) || !(n in VOICES)) throw fail("Choose one of the listed voices."); return writeSettings({ voice_speaker: n }); }
    default: throw fail("Unknown setting");
  }
}
