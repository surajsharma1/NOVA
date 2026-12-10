// Seed mailbox for the web demo: a believable Gmail inbox for a developer building NOVA. Times are "hours ago" so it never looks stale.
export const ME = "Demo User <demo@example.com>";
export const ME_ADDR = "demo@example.com";
export type SeedMsg = { me?: boolean; h: number; text: string; unread?: boolean; att?: [string, string, number][]; html?: string };
export type SeedThread = { subj: string; from: string; labels: string[]; user?: string[]; starred?: boolean; important?: boolean; msgs: SeedMsg[] };
export const USER_LABELS = [{ id: "Label_1", name: "Lumen Labs", color: "#4a86e8" }, { id: "Label_2", name: "Hackathon", color: "#16a766" }, { id: "Label_3", name: "Receipts", color: "#f2c960" }];

const P = ["INBOX", "CATEGORY_PERSONAL"], U = ["INBOX", "CATEGORY_UPDATES"], PR = ["INBOX", "CATEGORY_PROMOTIONS"];
const card = (title: string, body: string, cta: string) =>
  `<!doctype html><html><body style="margin:0;background:#f4f5f7;font-family:Segoe UI,Arial,sans-serif;color:#1f2430"><div style="max-width:560px;margin:0 auto;padding:24px"><div style="background:#fff;border-radius:12px;padding:24px;border:1px solid #e3e6ec"><h2 style="margin:0 0 12px;font-size:18px">${title}</h2><p style="line-height:1.55;font-size:14px;margin:0 0 18px">${body}</p><a data-href="#" style="display:inline-block;background:#5b4bff;color:#fff;padding:10px 18px;border-radius:8px;text-decoration:none;font-size:14px">${cta}</a></div><p style="font-size:12px;color:#8a90a0;text-align:center;margin-top:14px">You are receiving this because you are subscribed.</p></div></body></html>`;

export const THREADS: SeedThread[] = [
  { subj: "Re: NOVA pilot - security questions", from: "Dev Patel <dev@lumenlabs.io>", labels: P, user: ["Label_1"], important: true, msgs: [
    { h: 50, text: "Hi Suraj,\n\nBefore we roll NOVA out to the team, our security lead has three questions:\n1. Where are API keys stored?\n2. Does any audio leave the machine by default?\n3. Can we pin the model provider per project?\n\nThanks,\nDev" },
    { me: true, h: 30, text: "Hi Dev,\n\n1. Keys live in the OS keyring, never in plain files.\n2. No. Wake word and VAD run locally; audio only goes to the STT provider you choose, and only after the wake word.\n3. Yes, provider and model can be set per workflow.\n\nI will send a one pager tomorrow.\n\nSuraj" },
    { h: 2, unread: true, text: "Perfect, that answers most of it. Could you also share how the vault is encrypted? Sana wants to review the key derivation details.\n\nDev" } ] },
  { subj: "Hackathon submission checklist (due Friday 6 PM)", from: "AI Builders Hackathon <team@aibuilders.dev>", labels: P, user: ["Label_2"], important: true, msgs: [
    { h: 5, unread: true, text: "Hello builders,\n\nA reminder of what your submission needs:\n- Public demo link\n- 90 second walkthrough video\n- Repository link and a short README\n- Team members\n\nSubmissions close Friday at 18:00 IST. Good luck!\n\nThe AI Builders team" } ] },
  { subj: "[nova] Pull request #142: Add provider fallback router", from: "GitHub <notifications@github.com>", labels: U, msgs: [
    { h: 9, text: "kabir-singh opened a pull request.\n\nAdd provider fallback router: falls back to the next provider on 429 or 5xx, with per-provider cooldowns. Includes tests.", html: card("Pull request #142: Add provider fallback router", "<b>kabir-singh</b> opened a pull request in <b>nova</b>. Falls back to the next provider on 429 or 5xx, with per-provider cooldowns. Includes tests.", "View pull request") },
    { h: 3, unread: true, text: "kabir-singh pushed 2 commits to add-fallback-router.\n\n- fix: reset cooldown after a success\n- test: cover the all-providers-down case" } ] },
  { subj: "Your Cloudflare invoice is available", from: "Cloudflare Billing <billing@cloudflare.com>", labels: U, user: ["Label_3"], msgs: [
    { h: 28, text: "Your invoice for December is ready.\n\nAmount: USD 5.00 (Workers Paid)\nPaid with: Visa ending 4242", att: [["Invoice-CF-88213.pdf", "application/pdf", 64_000]] } ] },
  { subj: "Lunch on Saturday?", from: "Priya Nair <priya.nair@example.com>", labels: P, msgs: [
    { h: 76, text: "Hey! Are you free Saturday for lunch? New ramen place opened near Church Street." },
    { me: true, h: 70, text: "Yes! Office hours end at noon, so 1 pm works?" },
    { h: 69, text: "1 pm it is. I will book a table for two." } ] },
  { subj: "Mock interview next week", from: "Arjun Rao <arjun.rao@example.com>", labels: P, important: true, msgs: [
    { h: 20, text: "Hi Suraj, any chance we can do the mock system design interview on Tuesday after our 1:1? I have a real one coming up on Thursday." },
    { h: 6, unread: true, text: "Also, I pushed the auth tests you asked for. Would love a review when you get a moment." } ] },
  { subj: "Design review notes + contrast fixes", from: "Maya Krishnan <maya@pixelhaus.design>", labels: P, starred: true, msgs: [
    { h: 45, text: "Great review today! Attached are the updated overlay states with AA contrast.\n\nChanges:\n- Transcript text 4.8:1 on glass\n- Slower listening pulse\n- Collapsible tool trace\n\nMaya", att: [["overlay-states-v4.pdf", "application/pdf", 1_240_000], ["tokens.json", "application/json", 3200]] } ] },
  { subj: "Hacker Newsletter #712", from: "Hacker Newsletter <kale@hackernewsletter.com>", labels: PR, msgs: [
    { h: 33, text: "This week: A tiny database in 400 lines, why local-first software is back, and a deep dive into Wayland input latency.", html: card("Hacker Newsletter #712", "A tiny database in 400 lines. Why local-first software is back. A deep dive into Wayland input latency.", "Read this issue") } ] },
  { subj: "Your Linear weekly summary", from: "Linear <notifications@linear.app>", labels: U, msgs: [
    { h: 60, text: "This week in NOVA: 14 issues completed, 6 created, 3 in progress. Cycle 12 ends Friday." } ] },
  { subj: "Lena Fischer wants to connect on LinkedIn", from: "LinkedIn <invitations@linkedin.com>", labels: ["INBOX", "CATEGORY_SOCIAL"], msgs: [
    { h: 52, text: "Lena Fischer, AI Engineer at Berlin AI, wants to connect with you." } ] },
  { subj: "Weekend sale: 50% off Raspberry Pi accessories", from: "Robu.in <offers@robu.in>", labels: PR, msgs: [
    { h: 88, text: "Cases, cameras and HATs at half price until Sunday midnight.", html: card("Weekend sale", "Cases, cameras and HATs at 50% off until Sunday midnight.", "Shop the sale") } ] },
  { subj: "Booking confirmed: BLR to DEL, 15 Dec", from: "IndiGo <noreply@goindigo.in>", labels: P, user: ["Label_3"], starred: true, msgs: [
    { h: 120, text: "Your booking is confirmed.\n\nFlight 6E 2037\nBengaluru (BLR) 07:10 -> Delhi (DEL) 09:55\nPNR: K7QX2M\n\nWeb check-in opens 48 hours before departure.", att: [["Itinerary-K7QX2M.pdf", "application/pdf", 120_000]] } ] },
  { subj: "Rent receipt - December", from: "Mr. Hegde <landlord@example.com>", labels: P, user: ["Label_3"], msgs: [
    { h: 200, text: "Received rent for December. Thank you.\n\nRegards,\nHegde" } ] },
  { subj: "Your ticket: AI Engineers Meetup, Bengaluru", from: "Eventbrite <orders@eventbrite.com>", labels: U, msgs: [
    { h: 140, text: "You're going! 1 ticket for AI Engineers Meetup.\nDoors open 09:30. Bring this email or the QR code in the app." } ] },
  { subj: "Re: Contributing to NOVA?", from: "Kabir Singh <kabir@openvoice.org>", labels: P, important: true, msgs: [
    { h: 170, text: "Hi Suraj, I love what you are doing with NOVA. I would like to help with the provider fallback. Where should I start?" },
    { me: true, h: 160, text: "Thanks Kabir! Check issues labelled good first issue, and docs/providers.md. The router lives in core/ai.py." },
    { h: 100, text: "Got it. Opening a draft PR soon. One question: should cooldowns be per provider or per model?" },
    { me: true, h: 96, text: "Per provider to start, we can refine later. Keep it simple." } ] },
  { subj: "Security alert: new sign-in on Linux", from: "Google <no-reply@accounts.google.com>", labels: P, important: true, msgs: [
    { h: 300, text: "Your Google Account was just signed in to from a new Linux device. If this was you, you don't need to do anything." } ] },
  { subj: "Photos from Coorg", from: "Aarav Menon <aarav.menon@example.com>", labels: P, msgs: [
    { h: 240, text: "Finally sorted the photos! The sunrise at Raja's Seat came out great. Album link coming once I finish uploading.", att: [["raja-seat-sunrise.jpg", "image/jpeg", 2_800_000]] } ] },
  { subj: "Your BESCOM bill is ready", from: "BESCOM <noreply@bescom.in>", labels: U, user: ["Label_3"], msgs: [
    { h: 260, text: "Your electricity bill for November is INR 1,284. Due date: 20 December." } ] },
  { subj: "Welcome to the Whisper.cpp discussions", from: "GitHub Discussions <noreply@github.com>", labels: ["INBOX", "CATEGORY_FORUMS"], msgs: [
    { h: 400, text: "You joined the discussion: Best quantization for streaming on CPU. 12 new replies." } ] },
  { subj: "Dinner on Sunday", from: "Mom <mom@example.com>", labels: P, starred: true, msgs: [
    { h: 14, unread: true, text: "Beta, come for dinner on Sunday. I am making your favourite. Bring the laptop only if you promise not to use it at the table!" } ] },
  { subj: "Intro: NOVA demo access for Berlin AI", from: ME, labels: ["SENT"], msgs: [
    { me: true, h: 80, text: "Hi Lena,\n\nNice to meet you virtually. Here is a short intro to NOVA, a local-first desktop assistant. Happy to give you a demo walkthrough whenever suits you.\n\nBest,\nSuraj" } ] },
  { subj: "Invoice 1042 sent", from: ME, labels: ["SENT"], user: ["Label_1"], msgs: [
    { me: true, h: 110, text: "Hi Sana,\n\nAttached is invoice 1042 for November. Please let me know if you need anything else.\n\nThanks,\nSuraj", att: [["Invoice-1042.pdf", "application/pdf", 88_000]] } ] },
  { subj: "YOU HAVE WON a free laptop!!!", from: "Prize Desk <winner@claim-your-gift.biz>", labels: ["SPAM"], msgs: [
    { h: 30, unread: true, text: "Congratulations! Click now to claim your prize. Limited time only." } ] },
  { subj: "Old product newsletter", from: "ToolStack <hello@toolstack.io>", labels: ["TRASH"], msgs: [{ h: 500, text: "Our October product roundup is here." }] },
];
