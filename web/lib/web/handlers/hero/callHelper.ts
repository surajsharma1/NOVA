// The "Call helper" on the Assistant page: first-person interview/meeting answers chosen by keyword, plus a scripted call transcript.
import type { TranscriptLine } from "@/lib/types";

type Qa = { re: RegExp; q: string; means: string; answer: string };

const QA: Qa[] = [
  { re: /yourself|introduce|background/i, q: "Tell me about yourself.", means: "They want a short professional summary.",
    answer: "I'm a software engineer who likes building tools people use every day. Lately I've built NOVA, a local-first desktop assistant that handles notes, meetings and automations. I enjoy owning a product from the idea to the last detail." },
  { re: /nova|project|built|proud/i, q: "Tell me about a project you're proud of.", means: "They want a concrete example with your role and impact.",
    answer: "NOVA, a private desktop assistant I built solo. It records meetings with a live transcript, runs workflows and answers by voice, all on-device. Shipping it end to end taught me a lot about latency, privacy and keeping the UI simple." },
  { re: /weakness|improve/i, q: "What is your biggest weakness?", means: "They are checking self-awareness and growth.",
    answer: "I tend to polish too long before sharing. I've learned to ship a rough version early, get feedback, then refine. It has made my releases faster and better." },
  { re: /why.*(join|role|company|hire|us)/i, q: "Why do you want this role?", means: "They want to know your motivation and fit.",
    answer: "The work matches what I enjoy most: building reliable products with real users. I'd bring strong ownership, quick iteration and care about the details, and I'd grow quickly on your team." },
  { re: /conflict|disagree|difficult/i, q: "Tell me about a time you disagreed with a teammate.", means: "They want to see how you handle conflict.",
    answer: "On a design review we disagreed about the dashboard layout. I proposed testing both with five users, the data favoured cards, and we moved on with a shared decision. I focus on evidence rather than opinion." },
  { re: /scal|design|architect|system|cache|database/i, q: "How would you design this for scale?", means: "They want your approach to scaling and trade-offs.",
    answer: "I'd start from the read and write patterns, put a cache in front of the hot reads, keep services stateless so they scale horizontally, and queue slow work. I'd measure first and only add complexity where the numbers justify it." },
  { re: /salary|pay|compensation|expect/i, q: "What are your salary expectations?", means: "They are asking for a number or range.",
    answer: "I'm looking for a fair market range for this role and level. I'd like to understand the full scope first, and I'm confident we can find something that works for both sides." },
  { re: /deadline|pressure|stress|priorit/i, q: "How do you handle tight deadlines?", means: "They want to see how you prioritise under pressure.",
    answer: "I cut scope before quality: agree on the smallest version that delivers value, ship it, then iterate. I communicate early about risks so there are no surprises." },
  { re: /rest|graphql|api|react|typescript|python/i, q: "How do you choose between REST and GraphQL?", means: "They want a reasoned technical trade-off.",
    answer: "REST for simple, cacheable resources and public APIs; GraphQL when clients need flexible shapes across many related entities. I weigh team familiarity and tooling too, since the best choice is the one the team can run well." },
];

const GENERIC = { means: "A general question; answering with a structured approach.",
  answer: "Good question. I'd break it down: clarify the goal, look at the options and trade-offs, pick the simplest approach that meets the need, and validate it with real data. I can give a concrete example from my recent work if that helps." };

export function callAnswer(question: string, detailed: boolean): string {
  const hit = QA.find((x) => x.re.test(question));
  const q = (hit?.q ?? question.trim().replace(/\s+/g, " ")) || "Your question";
  const answer = hit?.answer ?? GENERIC.answer, means = hit?.means ?? GENERIC.means;
  return detailed ? `Question: ${q}\nWhat it means: ${means}\nAnswer: ${answer}` : `Question: ${q}\nAnswer: ${answer.split(". ").slice(0, 2).join(". ").replace(/\.?$/, ".")}`;
}

/** Scripted call: [seconds after listening started, speaker, text, isQuestion] */
const SCRIPT: [number, TranscriptLine["speaker"], string, boolean?][] = [
  [3, "Them", "Hi Suraj, thanks for joining. Can you hear me okay?"],
  [7, "Me", "Yes, loud and clear. Thanks for having me."],
  [12, "Them", "Great. Let's start easy. Can you tell me about yourself?", true],
  [30, "Me", "Sure. I'm a software engineer focused on local-first tools, most recently NOVA."],
  [38, "Them", "Interesting. What is a project you're really proud of?", true],
  [58, "Me", "That would be NOVA, a private desktop assistant."],
  [66, "Them", "How would you design something like that to scale to many users?", true],
  [88, "Them", "And what would you say is your biggest weakness?", true],
];

export const SCRIPT_LENGTH = SCRIPT.length;
const clock = (ms: number) => new Date(ms).toTimeString().slice(0, 8);

export function scriptLines(startedAt: number, upTo = Date.now()): (TranscriptLine & { at: number })[] {
  return SCRIPT.filter(([s]) => startedAt + s * 1000 <= upTo).map(([s, speaker, text, question]) => ({ t: clock(startedAt + s * 1000), speaker, text, question: question || undefined, at: s }));
}
