"use client";
import { useEffect, useState } from "react";
import { api } from "@/lib/bridge";
import { useNotify, useToast } from "@/lib/toast";
import type { AiConfig, ProvidersResp } from "@/lib/types";
import { Button } from "./Button";
import { ModelPicker } from "./ModelPicker";
import { Empty, Label, Tag, inputCls } from "./ui";

export function AssistantSetup() {
  const toast = useToast(), notify = useNotify();
  const [data, setData] = useState<ProvidersResp | null>(null);
  const [keys, setKeys] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState<string | null>(null);

  useEffect(() => { api<ProvidersResp>("ai.providers").then(setData).catch(toast); }, [toast]);
  if (!data) return <Empty>Loading…</Empty>;
  const cfg = data.config;

  const saveCfg = async (patch: Partial<AiConfig>) => {
    try { setData(await api<ProvidersResp>("ai.config.set", { config: { ...cfg, ...patch } })); } catch (e) { toast(e); }
  };
  const saveKey = async (id: string) => {
    setBusy(id);
    try {
      const r = await api<ProvidersResp>("ai.setKey", { provider: id, key: keys[id] ?? "" });
      setData(r); setKeys({ ...keys, [id]: "" });
      const row = r.providers.find((p) => p.id === id);
      notify(r.note || `Key verified${row?.auto ? ` — using ${row.auto}` : ""}`);
      if (!cfg.provider || !data.providers.find((p) => p.id === cfg.provider)?.hasKey) void saveCfg({ provider: id });
    } catch (e) { toast(e); } finally { setBusy(null); }
  };
  const removeKey = async (id: string) => { try { setData(await api<ProvidersResp>("ai.removeKey", { provider: id })); } catch (e) { toast(e); } };
  const setModel = (id: string, model: string) => {
    const models = { ...cfg.models };
    if (model) models[id] = model; else delete models[id];
    void saveCfg({ models });
  };
  const sttRow = data.providers.find((p) => p.id === cfg.stt.provider);

  return (
    <div className="grid gap-4">
      <section className="glass rounded-card p-5">
        <div className="flex items-center gap-2"><h2 className="flex-1 text-[16px] font-semibold">Providers & API keys</h2>
          <Tag tone={data.keyStore === "keyring" ? "ok" : "muted"}>{data.keyStore === "keyring" ? "keys in KDE Wallet" : "keys in a private file"}</Tag></div>
        <p className="mt-1 text-[12px] text-muted">Paste a key and press Save: NOVA checks that it works and chooses a model for you. Keys stay on this computer and are never shown again.</p>
        <div className="mt-4 grid gap-4">
          {data.providers.map((p) => (
            <div key={p.id} className={`rounded-btn border p-3 ${cfg.provider === p.id && p.hasKey ? "border-accent/60 bg-accent/5" : "border-line"}`}>
              <div className="flex items-center gap-3">
                <label className="flex flex-1 cursor-pointer items-center gap-2 font-medium">
                  <input type="radio" name="prov" disabled={!p.hasKey} checked={cfg.provider === p.id} onChange={() => saveCfg({ provider: p.id })} />{p.name}
                </label>
                {p.hasKey ? <Tag tone="ok">key works</Tag> : <Tag>no key</Tag>}
                {p.hasKey && <Button className="!h-8 !px-3" onClick={() => removeKey(p.id)}>Remove key</Button>}
              </div>
              <div className="mt-2 flex gap-2">
                <input className={inputCls} type="password" autoComplete="off" spellCheck={false} placeholder={p.hasKey ? "Replace key…" : "Paste API key"}
                  value={keys[p.id] ?? ""} onChange={(e) => setKeys({ ...keys, [p.id]: e.target.value })}
                  onKeyDown={(e) => e.key === "Enter" && (keys[p.id] ?? "").trim() && void saveKey(p.id)} />
                <Button disabled={!(keys[p.id] ?? "").trim() || busy === p.id} onClick={() => saveKey(p.id)}>{busy === p.id ? "Checking…" : "Save"}</Button>
              </div>
              {p.id === "custom" && (
                <div className="mt-2"><Label text="Base URL (https://… or http://localhost:11434/v1 for a local model)">
                  <input className={inputCls} value={cfg.customBase} onChange={(e) => setData({ ...data, config: { ...cfg, customBase: e.target.value } })}
                    onBlur={() => saveCfg({ customBase: cfg.customBase })} placeholder="http://localhost:11434/v1" /></Label></div>
              )}
              {p.hasKey && <ModelPicker p={p} onChange={(m) => setModel(p.id, m)} />}
              {p.keyUrl && !p.hasKey && <p className="mt-1.5 text-[11px] text-muted/70">Get a free key: {p.keyUrl}</p>}
            </div>
          ))}
        </div>
        <label className="mt-4 flex cursor-pointer items-center gap-2"><input type="checkbox" checked={cfg.fallback} onChange={(e) => saveCfg({ fallback: e.target.checked })} />
          If the selected provider is rate-limited or down, automatically try my other providers</label>
      </section>

      <section className="glass rounded-card p-5">
        <h2 className="text-[16px] font-semibold">Speech-to-text (call listening & dictation)</h2>
        <p className="mt-1 text-[12px] text-muted">Speech segments (never silence) are uploaded to this provider for transcription. Groq’s Whisper has a free tier and uses your Groq key.</p>
        <div className="mt-3 grid grid-cols-3 gap-3">
          <Label text="Provider"><select className={`${inputCls} !px-2`} value={cfg.stt.provider} onChange={(e) => saveCfg({ stt: { ...cfg.stt, provider: e.target.value } })}>
            {data.providers.filter((p) => p.id === "groq" || p.id === "custom").map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}</select></Label>
          <Label text={`Model (blank = auto${sttRow?.sttAuto ? ": " + sttRow.sttAuto : ""})`}><input className={inputCls} value={cfg.stt.model} placeholder={sttRow?.sttAuto || "auto"}
            onChange={(e) => setData({ ...data, config: { ...cfg, stt: { ...cfg.stt, model: e.target.value } } })} onBlur={() => saveCfg({ stt: cfg.stt })} /></Label>
          <Label text="Language"><select className={`${inputCls} !px-2`} value={cfg.stt.language === "hi" ? "hi" : "en"} onChange={(e) => saveCfg({ stt: { ...cfg.stt, language: e.target.value } })}>
            <option value="en">English</option><option value="hi">Hindi</option></select></Label>
        </div>
        <label className="mt-3 flex cursor-pointer items-center gap-2"><input type="checkbox" checked={cfg.saveTranscript} onChange={(e) => saveCfg({ saveTranscript: e.target.checked })} />
          Save the call transcript with the meeting (off = kept in memory only)</label>
      </section>
    </div>
  );
}
