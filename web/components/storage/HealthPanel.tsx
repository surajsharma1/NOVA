"use client";
import { bytes } from "@/lib/format";
import type { StorageHealth } from "@/lib/types";
import { Tag } from "../ui";

const LOW_UNALLOCATED = 5 * 1024 ** 3;   // Btrfs can report "no space left" below this, even with free space

/** What the admin helper found when it looked at the drives (Btrfs allocation and errors, last scrub, SMART). */
export function HealthPanel({ health }: { health: StorageHealth }) {
  const { btrfs, deviceErrors, scrub, smart } = health;
  const hasBtrfs = btrfs.size !== undefined && btrfs.unallocated !== undefined;
  if (!hasBtrfs && smart.length === 0) return null;
  const low = hasBtrfs && (btrfs.unallocated as number) < LOW_UNALLOCATED;
  return (
    <section className="glass grid gap-3 rounded-card p-5">
      <h2 className="text-[16px] font-semibold">Drive health</h2>
      {hasBtrfs && (
        <div className="grid gap-1 text-[13px]">
          <div className="flex items-center gap-2"><span className="flex-1 font-medium">Btrfs (system drive)</span>
            <Tag tone={low || deviceErrors ? "danger" : "ok"}>{low ? "low unallocated space" : deviceErrors ? "errors found" : "healthy"}</Tag></div>
          <p className="text-muted">{bytes(btrfs.used ?? 0)} used of {bytes(btrfs.size ?? 0)} · {bytes(btrfs.free ?? 0)} free · {bytes(btrfs.unallocated ?? 0)} not yet allocated</p>
          <p className="text-muted">Error counters: {deviceErrors === 0 ? "all zero" : `${deviceErrors} not zero`} · Last scrub: {scrub || "never run"}</p>
          {low && <p className="text-amber-400">Btrfs can report “no space left” even with free space when little is unallocated. Rebalancing fixes it:
            <code className="ml-1 select-all rounded bg-black/30 px-1.5 py-0.5">sudo btrfs balance start -dusage=50 /</code></p>}
        </div>
      )}
      {smart.map((d) => (
        <div key={d.device} className="flex items-center gap-2 text-[13px]"><span className="flex-1 font-mono">{d.device}</span>
          <Tag tone={d.passed ? "ok" : "danger"}>{d.passed ? "SMART passed" : "SMART warning"}</Tag></div>
      ))}
    </section>
  );
}
