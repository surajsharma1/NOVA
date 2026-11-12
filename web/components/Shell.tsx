"use client";
import type { ReactNode } from "react";
import { ShortcutProvider } from "@/lib/shortcuts";
import { usePathname } from "next/navigation";
import { ToastProvider } from "@/lib/toast";
import { BackgroundLayer, BackgroundProvider } from "./Background";
import { Dock } from "./Dock";
import { TopBar } from "./TopBar";
import { Window } from "./Window";
import { AuthGate } from "./AuthGate";
import { Palette } from "./Palette";
import { VaultDialog } from "./VaultDialog";
import { VersionGuard } from "./VersionGuard";

export function Shell({ children }: { children: ReactNode }) {
  const path = usePathname();
  const home = path === "/";
  return (
    <ToastProvider>
      <ShortcutProvider>
        <VersionGuard />
        <AuthGate>
          <BackgroundProvider>
            <BackgroundLayer />
            <Palette />
            <VaultDialog />
            <div className="relative z-10 h-screen overflow-hidden">
              <TopBar />
              <main className="app-main">
                {home ? children : <Window path={path}>{children}</Window>}
              </main>
              <Dock />
            </div>
          </BackgroundProvider>
        </AuthGate>
      </ShortcutProvider>
    </ToastProvider>
  );
}
