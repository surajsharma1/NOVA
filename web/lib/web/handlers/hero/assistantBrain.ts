// The demo's scripted "brain" for the Nova chat: keyword intents answered about NOVA itself, plus real actions on the notes/workflows stores.
import type { NovaDraft } from "@/lib/types";
import { appendToNote, createNote, findNote, listNotes } from "./notes";
import { webSearch } from "../../searchData";
import { findWorkflow, listWorkflows, runningNow, startRun } from "./workflows";

export type ToolCall = { name: string; label: string; args: Record<string, string>; text: string };
export type Reply = { calls: ToolCall[]; say: string; ok: boolean; draft?: NovaDraft; web?: string };

const has = (t: string, re: RegExp) => re.test(t);
const clip = (s: string, n: number) => (s.length > n ? `${s.slice(0, n - 1)}…` : s);
const bullet = (items: string[]) => items.map((i) => `• ${i}`).join("\n");
const cap = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);

const ABOUT = "I'm Nova, the assistant inside NOVA: a private Linux desktop app made for developers and engineers. I take the busy work out of your day: I search the web, read and answer your email, take notes, run automations, manage Docker and your projects, and talk with you by voice. Say “Hey Nova” or type, and I actually do the task instead of only describing it.";
const FEATURES = `Here's what I can do for you:\n${bullet([
  "Web: search the web, open the results and read the answer aloud",
  "Mail: read and summarise Gmail, write accurate replies to the right person, and send only after you say yes",
  "Automations: build one-click workflows (start a project, open sites, create notes, run commands) and trigger them by voice",
  "Dev day: Docker containers and logs, project launchers, meetings with live notes, and a calendar and task list",
  "Notes and files: markdown notes, a Drive-style file browser, and an encrypted vault",
  "Voice: the wake word “Hey Nova”, spoken answers and dictation",
  "Music: a built-in player plus control of your music apps",
])}\nEverything runs on your Linux computer, and anything that sends, deletes or stops something asks first.`;
const BRAIN = "NOVA does not need a big model on your laptop. For understanding you, use a free cloud key (Groq, Gemini, OpenRouter and others, set up once in Assistant → Setup), or point it at a local one through Ollama. Only the text of a question is sent, never your files. On the desktop, run ./start.sh --check and NOVA tells you which setup suits your machine.";

function noteTitle(raw: string): string {
  const m = raw.match(/\bnotes?\b\s*(?:called|named|titled|about|on|for|:|-)?\s*[“"']?(.*?)[”"']?\s*$/i);
  const t = (m?.[1] ?? "").replace(/^(called|named|titled)\s+/i, "").trim();
  return cap(t).slice(0, 80);
}

function actCreateNote(text: string): Reply {
  const title = noteTitle(text) || "Untitled note";
  const id = createNote(title, "");
  return { ok: true, calls: [{ name: "create_note", label: "Create note", args: { title }, text: `Created note #${id}` }],
    say: `Done. I created a note called “${title}”. Open the Notes page and it's at the top of your list.` };
}

function actAppend(text: string): Reply | null {
  const m = text.match(/\b(?:add|append|put|write)\b.*?\b(?:to|in|into)\s+(?:my\s+)?(.+?)\s+note\s*[:,-]?\s*(.+)$/i);
  if (!m) return null;
  const note = findNote(m[1]);
  if (!note) return { ok: false, calls: [{ name: "find_note", label: "Find note", args: { name: m[1] }, text: "No match" }], say: `I couldn't find a note called “${m[1]}”. Say “list my notes” to see what you have.` };
  appendToNote(note.id, `- ${m[2].trim()}`);
  return { ok: true, calls: [{ name: "find_note", label: "Find note", args: { name: m[1] }, text: `#${note.id} ${note.title}` }, { name: "append_note", label: "Add to note", args: { text: m[2].trim() }, text: "Appended" }],
    say: `Added that to “${note.title}”.` };
}

function actListNotes(): Reply {
  const notes = listNotes("", 0);
  const shown = notes.slice(0, 6).map((n) => `${n.pinned ? "📌 " : ""}${n.title || "Untitled"}`);
  return { ok: true, calls: [{ name: "list_notes", label: "List notes", args: {}, text: `${notes.length} notes` }],
    say: `You have ${notes.length} notes. The latest:\n${bullet(shown)}${notes.length > 6 ? "\n…and more on the Notes page." : ""}` };
}

function actRunWorkflow(text: string): Reply | null {
  const words = text.toLowerCase().replace(/[^a-z0-9 ]/g, " ").split(/\s+/).filter((w) => w.length > 2 && !["run", "the", "start", "workflow", "automation", "please", "launch", "kick", "off", "my", "trigger"].includes(w));
  const wf = listWorkflows().map((w) => ({ w, score: words.filter((x) => w.name.toLowerCase().includes(x)).length })).filter((x) => x.score > 0).sort((a, b) => b.score - a.score)[0]?.w
    ?? findWorkflow(text.replace(/.*\b(run|start|trigger)\b\s*(the|my)?\s*/i, "").replace(/\s*workflow\s*$/i, ""));
  if (!wf) {
    return { ok: false, calls: [{ name: "list_workflows", label: "List workflows", args: {}, text: `${listWorkflows().length} workflows` }],
      say: `I'm not sure which workflow you mean. You have:\n${bullet(listWorkflows().map((w) => w.name))}\nTry “run ${listWorkflows()[0]?.name.toLowerCase()}”.` };
  }
  try {
    const runId = startRun(wf.id);
    return { ok: true, calls: [{ name: "run_workflow", label: "Run workflow", args: { name: wf.name }, text: `Started run #${runId}` }],
      say: `Started “${wf.name}” (${wf.steps.length} step${wf.steps.length === 1 ? "" : "s"}). Open the Workflows page to watch it go.` };
  } catch (e) {
    return { ok: false, calls: [{ name: "run_workflow", label: "Run workflow", args: { name: wf.name }, text: (e as Error).message }], say: `${(e as Error).message}.` };
  }
}

function emailDraft(text: string): Reply {
  const reply = has(text, /\breply\b/i);
  const saying = text.match(/(?:saying|say|that)\s*:?\s*(.+)$/i)?.[1]?.trim();
  const to = text.match(/\bto\s+([A-Za-z][\w .'-]{1,30}?)(?:\s+(?:about|saying|that|with)\b|$)/i)?.[1]?.trim();
  const body = saying ? `Hi,\n\n${cap(saying.replace(/\.$/, ""))}.\n\nThanks,\nSuraj` : "Hi,\n\nThanks for reaching out. I'll take a look and get back to you by tomorrow.\n\nThanks,\nSuraj";
  const fields = reply ? { to: "elena@acme-design.example", subject: "Re: Dashboard review — next steps", body } : { to: to ? `${to.toLowerCase().replace(/\s+/g, ".")}@example.com` : "", subject: "Quick follow-up", body };
  const draft: NovaDraft = { tool: reply ? "reply_email" : "send_email", fields, question: reply ? `Reply to Elena Rossi, “Dashboard review — next steps”, saying: ${saying ?? "I'll check and get back"}?` : `Send this email${to ? ` to ${to}` : ""}?` };
  return { ok: true, draft, calls: [{ name: reply ? "read_email" : "compose_email", label: reply ? "Read latest email" : "Compose email", args: {}, text: reply ? "Elena Rossi · Dashboard review — next steps" : "Draft ready" }, { name: "approval", label: "Waiting for your yes", args: {}, text: "Nothing is sent until you confirm" }],
    say: "I've written a draft. Check it below, edit anything you like, then say yes to send it, or save it as a draft." };
}

function webSearchReply(text: string): Reply {
  const query = text.replace(/^(please\s+)?(search( the web)?( for)?|google|look up|lookup|find online)\s+/i, "").replace(/[?.!]+$/, "").trim() || text;
  const answer = webSearch(query).answer;
  return { ok: true, web: query, calls: [{ name: "web_search", label: "Search the web", args: { query: clip(query, 60) }, text: "Results opened" }],
    say: answer ? `${answer.heading}. I opened the search results in a browser window so you can check the sources.` : `I searched the web for “${clip(query, 50)}” and opened the results in a browser window. On the desktop I can also read the best answer aloud.` };
}

const SIMPLE: { re: RegExp; calls?: ToolCall[]; say: string }[] = [
  { re: /^(hi|hello|hey|yo|good (morning|afternoon|evening))\b/i, say: "Hi Suraj! What can I do for you? I can take notes, run your workflows, check mail or your calendar, or tell you what NOVA can do." },
  { re: /\b(thanks|thank you|cheers)\b/i, say: "Anytime." },
  { re: /\b(who|what)\b.*\b(are you|is nova|is this)\b|\babout nova\b|\bwhat does nova\b|\bintroduce\b/i, say: ABOUT },
  { re: /\b(features?|what can you do|capabilit|help|what.*(do|can) (you|nova))\b/i, say: FEATURES },
  { re: /\b(local (model|llm)|llm|run (it |nova )?on my (pc|laptop|computer)|gpu|which model|ollama|api key|free key)\b/i, say: BRAIN },
  { re: /wake ?word|hey nova|voice|speak|listen|say.*nova/i, say: "Say “Hey Nova” and I start listening, then I answer out loud. A small on-device model spots the wake word, so nothing is streamed anywhere until you've woken me. You can lock it to your own voice in Settings so a podcast doesn't trigger me." },
  { re: /privat|local|offline|data|cloud|secure|safe|trust/i, say: "NOVA is local-first. Your notes, meetings and recordings live on your computer, speech detection runs on-device, and only the text of a question goes to your chosen AI provider when you ask. There are no accounts, no ads and no telemetry." },
  { re: /vault|encrypt|password|secret/i, say: "The Vault is an encrypted folder inside NOVA. You unlock it with a passphrase, it mounts like a normal folder, and it locks again when you're done or the app is idle. Files inside never leave your machine." },
  { re: /meeting|transcript|record|call/i, calls: [{ name: "meeting_state", label: "Check meeting", args: {}, text: "No meeting in progress" }], say: "Meetings: press Start and NOVA records, lets you jot timestamped notes and builds a live transcript of the call (them and you). While you listen, I can suggest answers to questions that come up, and afterwards I save a summary to Notes. No meeting is running right now." },
  { re: /mail|inbox|gmail|e-?mail/i, calls: [{ name: "mail_unread", label: "Check unread mail", args: {}, text: "3 unread" }], say: "You have 3 unread emails:\n• Elena Rossi — Dashboard review: next steps\n• GitHub — [nova] CI passed on main\n• Priya N. — Contrast ratios for dark theme\nSay “reply to the last email saying I'll check” and I'll draft it." },
  { re: /calendar|agenda|schedule|today|event|task|todo|to-do/i, calls: [{ name: "calendar_today", label: "Read calendar", args: { range: "today" }, text: "3 events, 2 tasks" }], say: "Today you have:\n• 11:00 Product sync (30 min)\n• 14:30 Acme design review\n• 17:00 Demo recording slot\nOpen tasks: record the demo video; send the invoice." },
  { re: /docker|container|compose|image/i, calls: [{ name: "docker_ps", label: "List containers", args: {}, text: "4 running" }], say: "4 containers are running: web (port 3000), api (8000), postgres (5432) and redis (6379). All healthy. Ask me for the logs of any of them." },
  { re: /music|song|track|playing|spotify|play\b|next track|volume/i, calls: [{ name: "music_state", label: "Check player", args: {}, text: "Playing" }], say: "Playing “Midnight City” by M83 in NOVA's player. Say “next track” or “pause” any time." },
  { re: /disk|storage|space|cpu|memory|ram|biggest files/i, calls: [{ name: "disk_usage", label: "Check disks", args: {}, text: "62% used" }], say: "Your main drive is 62% full (284 GB free of 750 GB). The biggest space users are Docker images (38 GB) and ~/Downloads (21 GB). I can walk you through a safe cleanup on the Storage page." },
  { re: /theme|settings?|dark|light mode|open the/i, say: "Settings has theme, wake word, voice, AI providers and your answer preferences. Open the Settings page from the dock, or tell me what to change." },
  { re: /who (made|built|created)|author|developer|suraj/i, say: "NOVA is built by Suraj, a solo developer who wanted one private, local place for everything he does at his desk." },
  { re: /demo|scripted|fake|real ai|really/i, say: "Full honesty: this web demo runs without a backend, so my replies are scripted. The desktop app connects to a real model of your choice (Groq, Gemini, OpenRouter, Mistral, a local one…) and runs real tools. Notes and workflows here are fully interactive though." },
];

export function respond(raw: string): Reply {
  const text = raw.trim();
  if (has(text, /\bnote\b/i) && has(text, /\b(create|make|new|start|take|write|jot)\b/i) && !has(text, /\b(add|append)\b.*\bto\b/i)) return actCreateNote(text);
  if (has(text, /\b(add|append|put)\b.*\b(to|in|into)\b.*\bnote\b/i)) { const r = actAppend(text); if (r) return r; }
  if (has(text, /\bnotes?\b/i) && has(text, /\b(list|show|what|which|my|find|search)\b/i)) return actListNotes();
  if (has(text, /\b(reply|email|e-mail)\b/i) && has(text, /\b(reply|send|write|draft|compose)\b/i)) return emailDraft(text);
  if (has(text, /\bworkflows?\b/i) && has(text, /\b(running|status|active|progress)\b/i)) {
    const r = runningNow();
    return { ok: true, calls: [{ name: "workflow_status", label: "Check workflows", args: {}, text: r ?? "idle" }], say: r ? `Yes, “${r}” is running right now.` : "No workflow is running at the moment." };
  }
  if (has(text, /\bworkflows?\b/i) && has(text, /\b(list|show|what|which|my)\b/i) && !has(text, /\brun\b/i)) {
    const w = listWorkflows();
    return { ok: true, calls: [{ name: "list_workflows", label: "List workflows", args: {}, text: `${w.length} workflows` }], say: `You have ${w.length} workflows:\n${bullet(w.map((x) => x.name))}\nSay “run” and a name to start one.` };
  }
  if (!has(text, /\bproject\b/i) && (has(text, /\b(run|trigger|kick off)\b/i) || has(text, /\bworkflow\b/i) || has(text, /\bstart (my )?(coding|morning|deploy|deep|friday)/i))) { const r = actRunWorkflow(text); if (r) return r; }
  if (has(text, /\bprojects?\b/i)) {
    const start = has(text, /\b(start|open|launch)\b/i);
    return { ok: true, calls: [{ name: start ? "start_project" : "list_projects", label: start ? "Start project" : "List projects", args: start ? { project: "NOVA" } : {}, text: start ? "Editor and terminals opened" : "NOVA, Portfolio, Acme dashboard" }],
      say: start ? "Starting your NOVA project: editor, terminals and the dev server. On the desktop app this opens everything in one go." : "Your projects: NOVA, Portfolio and Acme dashboard. Say “start my NOVA project” to open one." };
  }
  if (has(text, /^(search|google|look up|lookup|find online|search the web for|search for)\b/i) || (has(text, /^(what|who|where|when|why|how)\b/i) && !has(text, /\bnova\b|\b(you|your)\b/i) && !SIMPLE.some((x) => x.re.test(text)))) return webSearchReply(text);
  const hit = SIMPLE.find((s) => s.re.test(text));
  if (hit) return { ok: true, calls: hit.calls ?? [], say: hit.say };
  return webSearchReply(text);
}
