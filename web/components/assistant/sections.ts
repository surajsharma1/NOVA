/** What Nova can do in each part of NOVA, as one-click examples. The assistant understands many other phrasings; these are starting points. */
export type SectionHelp = { id: string; label: string; hint: string; examples: string[] };

export const SECTIONS: SectionHelp[] = [
  { id: "mail", label: "Mail", hint: "Read, search, reply and organise Gmail", examples: ["What's unread in my mail?", "Read my latest email", "Reply to the last email saying I'll check and get back"] },
  { id: "calendar", label: "Calendar & tasks", hint: "Agenda, events and to-dos", examples: ["What's on my calendar today?", "What are my tasks?", "Add a task: send the invoice"] },
  { id: "notes", label: "Notes", hint: "Create, find and edit notes", examples: ["List my notes", "Create a note called Ideas", "Add to my Ideas note: try a dark theme"] },
  { id: "meeting", label: "Meetings", hint: "Start, note and summarise", examples: ["Start a meeting", "Add a meeting note: follow up on pricing", "Summarise my last meeting"] },
  { id: "projects", label: "Projects", hint: "Open your whole workspace in one go", examples: ["List my projects", "Start my NOVA project", "Pin the NOVA project"] },
  { id: "workflows", label: "Workflows", hint: "Run your saved automations", examples: ["List my workflows", "Run the deploy workflow", "Is a workflow running?"] },
  { id: "docker", label: "Docker", hint: "Containers, logs and restarts", examples: ["Which containers are running?", "Show the logs of the web container", "Restart the web container"] },
  { id: "music", label: "Music", hint: "NOVA's player and your music apps", examples: ["What's playing?", "Next track", "Play Kesariya on Spotify"] },
  { id: "storage", label: "Storage & system", hint: "Space, big files and cleanup", examples: ["How much disk space do I have?", "What are the biggest files in Downloads?", "What's using my CPU?"] },
  { id: "settings", label: "Settings & apps", hint: "Theme, volume and opening things", examples: ["Switch to the NOVA theme", "Open the Notes section", "Volume 40"] },
];
