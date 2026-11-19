"use client";
import { api } from "@/lib/bridge";
import { useNotify, useToast } from "@/lib/toast";
import type { BluetoothStatus } from "@/lib/types";
import { Tag } from "../ui";
import { useBluetooth } from "./useBluetooth";

/** Settings for controlling NOVA's music player from Bluetooth headsets, speakers and car kits. */
export function BluetoothControl() {
  const toast = useToast(), notify = useNotify();
  const { status, setStatus } = useBluetooth();
  const setProxy = (value: boolean) => api<BluetoothStatus>("bluetooth.setProxy", { value }).then((s) => { setStatus(s); notify("Saved"); }).catch(toast);

  return (
    <section id="bluetooth" className="glass grid gap-3 rounded-card p-5 lg:col-span-2">
      <div className="flex items-center gap-2">
        <h2 className="flex-1 text-[16px] font-semibold">Bluetooth control</h2>
        {status && <Tag tone={status.player ? "ok" : "danger"}>{status.player ? "NOVA player ready" : "Player not reachable"}</Tag>}
      </div>
      <p className="text-[13px] text-muted">
        Play, pause, next and previous on your Bluetooth headset, speaker or car kit control NOVA’s player (My folder) the same way they control any
        media player on KDE. Start a song in NOVA once, then use the buttons on the device.
      </p>
      <div className="text-[13px]">
        {status && status.devices.length > 0
          ? status.devices.map((d) => <span key={d.name} className="mr-2 inline-block"><Tag tone="accent">{d.name}</Tag></span>)
          : <span className="text-muted">No Bluetooth audio device is connected right now.</span>}
      </div>
      {status && !status.player && <p className="text-[13px] text-danger">NOVA could not register its player on the desktop media bus, so device buttons cannot reach it.</p>}
      {status?.proxy.available && (
        <label className="flex cursor-pointer items-start gap-3">
          <input type="checkbox" className="mt-1" checked={status.proxy.enabled || status.proxy.active} onChange={(e) => void setProxy(e.target.checked)} />
          <span><span className="block">Show the song and progress on the device</span>
            <span className="block text-[12px] text-muted">Starts BlueZ’s media link (mpris-proxy) for your user so headsets with a display, car kits and watches see the title, artist and position, and can change the volume and seek. Runs as you, not as root.</span></span>
        </label>
      )}
    </section>
  );
}
