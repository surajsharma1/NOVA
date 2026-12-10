// The sample "Demo vault" contents: a believable folder tree. Binary files point at static assets; text files carry real content.
export type VEntry = {
  path: string; dir: boolean; size: number; mtime: number;
  url?: string;          // static asset under /vault-demo or /backgrounds
  text?: string;         // inline text content
  dataUrl?: string;      // a file the visitor imported (<= 2 MB)
  mime?: string;
};

const DAY = 86400;
const BG: [string, number, number][] = [
  ["holographic-layers", 2336851, 38309], ["jatin-gajjar", 4433973, 25764], ["metallic-ribbons", 1325261, 24979], ["milad-fakurian", 659138, 7553],
  ["montylov", 2241567, 22862], ["phantom", 2516712, 20786], ["ryunosuke-kikuno", 771038, 16629], ["translucent-ribbons", 531000, 18337],
];
const nice = (s: string) => s.split("-").map((w) => w[0].toUpperCase() + w.slice(1)).join(" ");

export function seedEntries(t0: number): VEntry[] {
  const out: VEntry[] = [];
  const dir = (path: string, days: number) => out.push({ path, dir: true, size: 0, mtime: t0 - days * DAY });
  const txt = (path: string, text: string, days: number, mime = "text/plain") => out.push({ path, dir: false, size: new TextEncoder().encode(text).length, mtime: t0 - days * DAY, text, mime });
  const asset = (path: string, url: string, size: number, days: number, mime: string) => out.push({ path, dir: false, size, mtime: t0 - days * DAY, url, mime });

  txt("README.txt", "Welcome to the NOVA demo vault.\n\nEverything here is sample data. In the real app these files are encrypted with AES-256 and their names are hidden on disk.\nIn this web demo nothing is encrypted and nothing leaves your browser: your changes are saved in this browser only.\n\nTry it: open folders, preview images, play the video and audio, make a folder, rename, delete, or drop your own files into the window.\n", 30);

  dir("Documents", 20); dir("Documents/Reports", 12); dir("Documents/Contracts", 40);
  txt("Documents/Welcome to your vault.md", "# Welcome to your vault\n\nThis is a **private, encrypted space** for the files that matter.\n\n## What you can do\n\n- Keep documents, photos and videos out of sight\n- Preview them without leaving the vault\n- Lock it and everything disappears from disk\n\n> Tip: type `nova` on the Home screen to open the vault from anywhere.\n", 28, "text/markdown");
  txt("Documents/Meeting notes 2026-11.md", "# Product sync, 12 November\n\n**Attendees:** Asha, Ben, Chloe, Dev\n\n## Decisions\n1. Ship the assistant overlay in v2.\n2. Move recordings to the vault by default.\n3. Retire the old QML interface.\n\n## Actions\n- [x] Asha: draft release notes\n- [ ] Ben: benchmark transcription on CPU\n- [ ] Chloe: design the vault door animation\n", 25, "text/markdown");
  asset("Documents/Quarterly summary.pdf", "/vault-demo/quarterly-summary.pdf", 820, 18, "application/pdf");
  txt("Documents/Reports/budget-2026.csv", "category,q1,q2,q3,q4\nInfrastructure,12400,13100,12900,14200\nDesign,8200,8200,9100,9100\nMarketing,15000,18000,21000,26500\nSupport,6400,6600,7000,7300\nTotal,42000,45900,50000,57100\n", 10, "text/csv");
  txt("Documents/Reports/roadmap.json", JSON.stringify({ product: "NOVA", version: "2.0", milestones: [{ name: "Assistant overlay", status: "done" }, { name: "Private vault", status: "done" }, { name: "Meeting recorder", status: "in-progress", eta: "2027-01-15" }, { name: "Mobile companion", status: "planned" }] }, null, 2) + "\n", 8, "application/json");
  txt("Documents/Contracts/nda-template.txt", "MUTUAL NON-DISCLOSURE AGREEMENT (SAMPLE)\n\nThis sample agreement is between Party A and Party B.\n\n1. Confidential Information includes all non-public material shared between the parties.\n2. Each party will protect it with the same care it gives its own.\n3. Obligations last for three (3) years from the date of signing.\n\nThis is placeholder text for the demo and has no legal effect.\n", 40);

  dir("Photos", 15); dir("Photos/Wallpapers", 15); dir("Photos/Thumbnails", 15); dir("Photos/Favourites", 6);
  BG.forEach(([n, big, small], i) => {
    asset(`Photos/Wallpapers/${nice(n)}.jpg`, `/backgrounds/${n}.jpg`, big, 15 - i, "image/jpeg");
    asset(`Photos/Thumbnails/${n}.jpg`, `/backgrounds/thumbs/${n}.jpg`, small, 15 - i, "image/jpeg");
  });
  [0, 3, 5].forEach((i) => asset(`Photos/Favourites/${nice(BG[i][0])}.jpg`, `/backgrounds/${BG[i][0]}.jpg`, BG[i][1], 6, "image/jpeg"));

  dir("Videos", 9);
  asset("Videos/Launch reel.mp4", "/vault-demo/launch-reel.mp4", 279511, 9, "video/mp4");
  asset("Videos/Team offsite.mp4", "/vault-demo/team-offsite.mp4", 108531, 21, "video/mp4");

  dir("Music", 14); dir("Music/Playlists", 14);
  asset("Music/Theme sketch.mp3", "/vault-demo/theme-sketch.mp3", 48658, 14, "audio/mpeg");
  txt("Music/Playlists/focus.m3u", "#EXTM3U\n#EXTINF:8,Theme sketch\nTheme sketch.mp3\n", 14);

  dir("Projects", 3); dir("Projects/nova-web", 3); dir("Projects/nova-web/src", 3);
  txt("Projects/todo.md", "# Todo\n\n- [x] Build the vault browser\n- [x] Add previews for video and audio\n- [ ] Write the user guide\n- [ ] Record the demo walkthrough\n", 3, "text/markdown");
  txt("Projects/nova-web/README.md", "# nova-web\n\nThe web edition of NOVA. A static export that runs entirely in the browser with a mock engine.\n\n```bash\npnpm install\npnpm dev\n```\n", 3, "text/markdown");
  txt("Projects/nova-web/package.json", JSON.stringify({ name: "nova-web", private: true, scripts: { dev: "next dev", build: "next build" }, dependencies: { next: "^15.0.0", react: "^19.0.0" } }, null, 2) + "\n", 3, "application/json");
  txt("Projects/nova-web/src/index.ts", "export function greet(name: string): string {\n  return `Hello, ${name}. Your vault is ready.`;\n}\n\nconsole.log(greet(\"NOVA\"));\n", 3);

  dir("Secrets", 5); dir("Secrets/Identity", 5);
  txt("Secrets/recovery-codes.txt", "SAMPLE RECOVERY CODES (not real)\n\n4F7K-9Q2M\nB8TX-1L6C\nR3ZD-7W5N\nH2PV-8Y4J\n", 5);
  txt("Secrets/api-keys.env", "# Sample values for the demo only\nNOVA_API_KEY=demo-000000000000\nSTORAGE_TOKEN=demo-not-a-real-token\n", 5);
  txt("Secrets/.hidden-note.txt", "You found a hidden file. Tick \"Hidden\" in the vault toolbar to show files like this one.\n", 5);
  asset("Secrets/Identity/ID card (sample).jpg", "/backgrounds/thumbs/phantom.jpg", 20786, 5, "image/jpeg");
  return out;
}
