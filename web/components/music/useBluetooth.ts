"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "@/lib/bridge";
import { useInterval } from "@/lib/hooks";
import type { BluetoothStatus } from "@/lib/types";

/** Connected Bluetooth audio devices and the media link, refreshed while the page is open. A slow check never overlaps
 *  the next one, and a failed check keeps showing the last known state. */
export function useBluetooth() {
  const [status, setStatus] = useState<BluetoothStatus | null>(null);
  const checking = useRef(false);
  const refresh = useCallback(async () => {
    if (checking.current) return;
    checking.current = true;
    try { setStatus(await api<BluetoothStatus>("bluetooth.status")); } catch { /* keep the last known status */ } finally { checking.current = false; }
  }, []);
  useEffect(() => { void refresh(); }, [refresh]);
  useInterval(refresh, 5000);
  return { status, setStatus };
}
