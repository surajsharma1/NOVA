import type { Metadata } from "next";
import type { ReactNode } from "react";
import { Shell } from "@/components/Shell";
import "./globals.css";
import "./threeui.css";

export const metadata: Metadata = { title: "NOVA" };

// The UI never talks to the network; only the local nova:// origin is allowed.
const CSP = [
  "default-src 'none'", "script-src 'self' nova: 'unsafe-inline'", "style-src 'self' nova: 'unsafe-inline'",
  "img-src 'self' nova: data: blob:", "font-src 'self' nova: data:", "media-src 'self' nova: blob:", "connect-src 'self' nova:",
  "base-uri 'none'", "form-action 'none'",
].join("; ");

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en">
      <head>{process.env.NODE_ENV === "production" && <meta httpEquiv="Content-Security-Policy" content={CSP} />}</head>
      <body><Shell>{children}</Shell></body>
    </html>
  );
}
