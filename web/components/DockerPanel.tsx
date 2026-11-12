"use client";
import { useCallback, useEffect, useState } from "react";
import { api } from "@/lib/bridge";
import { useInterval } from "@/lib/hooks";
import type { DockerInfo } from "@/lib/types";
import { MissingTool } from "./MissingTool";
import { Tag } from "./ui";

export function useDockerState(refreshMs = 5000) {
  const [info, setInfo] = useState<DockerInfo | null>(null);
  const load = useCallback(() => {
    api<DockerInfo>("docker.ps").then(setInfo).catch((e) => setInfo({ status: "error", message: String(e.message ?? e), containers: [] }));
  }, []);
  useEffect(load, [load]);
  useInterval(load, refreshMs);
  return { info, reload: load };
}
export const useDocker = (refreshMs = 5000) => useDockerState(refreshMs).info;

export function DockerPanel() {
  const { info, reload } = useDockerState();
  const tone = !info ? "muted" : info.status === "ok" ? "ok" : info.status === "stopped" || info.status === "missing" ? "muted" : "danger";
  return (
    <section className="glass rounded-card p-5">
      <div className="flex items-center gap-3">
        <h2 className="flex-1 text-[16px] font-semibold">Docker</h2>
        <Tag tone={tone}>{info ? info.status : "checking…"}</Tag>
      </div>
      <p className="mt-2 text-muted">{info?.message ?? "Checking Docker…"}</p>
      {info?.status === "missing" && <MissingTool id="docker" onFixed={reload} />}
      {info && info.containers.length > 0 && (
        <table className="mt-3 w-full text-left text-[13px]">
          <thead className="text-muted"><tr><th className="py-1">Name</th><th>Image</th><th>Status</th><th>Ports</th></tr></thead>
          <tbody>
            {info.containers.map((c) => (
              <tr key={c.id} className="border-t border-line/60">
                <td className="py-1.5 font-medium">{c.name}</td><td className="text-muted">{c.image}</td>
                <td>{c.status}</td><td className="truncate text-muted">{c.ports}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      <p className="mt-3 text-[11px] text-muted/70">Refreshes every 5 seconds</p>
    </section>
  );
}
