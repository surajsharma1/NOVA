"use client";
import type { ReactNode } from "react";
import { ShortcutProvider } from "@/lib/shortcuts";
import { usePathname, useRouter } from "next/navigation";
import { useEffect } from "react";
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
  const router = useRouter();
  const home = path === "/";
  // lets the desktop side (a voice command, the tray) send this window to a page without reloading it
  useEffect(() => { (window as unknown as { __novaGo?: (p: string) => void }).__novaGo = (p) => router.push(p); }, [router]);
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
