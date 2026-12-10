// Pretend web search for the demo browser window: a few known answers, otherwise generic results. Every address uses the reserved .example domain.
export type SearchResult = { title: string; url: string; snippet: string };
export type SearchPage = { answer?: { heading: string; text: string }; results: SearchResult[] };

const KNOWN: { re: RegExp; heading: string; text: string }[] = [
  { re: /capital of france/i, heading: "Paris", text: "Paris is the capital and largest city of France, on the river Seine in the north of the country." },
  { re: /capital of (india)/i, heading: "New Delhi", text: "New Delhi is the capital of India." },
  { re: /capital of (germany)/i, heading: "Berlin", text: "Berlin is the capital and largest city of Germany." },
  { re: /\b(docker)\b.*\b(prune|clean)/i, heading: "docker system prune", text: "Removes stopped containers, unused networks and dangling images. Add -a to remove all unused images and --volumes for unused volumes." },
  { re: /\bgit\b.*\b(undo|revert)\b.*\bcommit/i, heading: "git reset --soft HEAD~1", text: "Undo the last commit and keep your changes staged. Use git revert <sha> to undo a commit that is already pushed." },
];

const SITES = ["docs.example", "wiki.example.org", "dev-answers.example", "learn.example.com", "news.example.net"];

export function webSearch(raw: string): SearchPage {
  const q = raw.trim().replace(/\s+/g, " ") || "NOVA";
  const slug = encodeURIComponent(q.toLowerCase().replace(/[^a-z0-9]+/g, "-")).slice(0, 40);
  const known = KNOWN.find((k) => k.re.test(q));
  const topic = q.replace(/^(what|who|where|when|why|how)( is| are| was| do| does| to)?\s+/i, "").replace(/^(the|a|an)\s+/i, "") || q;
  const titles = [`${q} - complete guide`, `${topic}: explained simply`, `${q}: questions and answers`, `A beginner's overview of ${topic}`, `Latest on ${topic}`];
  return {
    answer: known ? { heading: known.heading, text: known.text } : undefined,
    results: titles.map((title, i) => ({ title, url: `https://${SITES[i]}/${slug}`, snippet: `A sample result for “${q}”. In the desktop app this is a real page from your browser; the demo shows pretend results so nothing leaves your computer.` })),
  };
}
