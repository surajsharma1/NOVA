"use client";

// Last resort when even the app shell fails to draw.
export default function GlobalError({ error, reset }: { error: Error; reset: () => void }) {
  return (
    <html lang="en">
      <body style={{ background: "#0F1115", color: "#E6E8EE", fontFamily: "system-ui, sans-serif", display: "grid", placeItems: "center", height: "100vh", margin: 0 }}>
        <div style={{ maxWidth: 520, padding: 24 }}>
          <h1>NOVA hit a problem</h1>
          <p style={{ color: "#8B93A7" }}>Try again. If it keeps happening, quit NOVA from the tray and start it again.</p>
          <pre style={{ whiteSpace: "pre-wrap", color: "#FF5C6C", fontSize: 12 }}>{error.message}</pre>
          <button onClick={reset} style={{ padding: "8px 16px", borderRadius: 8, border: 0, background: "#7C5CFF", color: "white", cursor: "pointer" }}>Try again</button>
        </div>
      </body>
    </html>
  );
}
