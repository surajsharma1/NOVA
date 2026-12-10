"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import { useToast } from "@/lib/toast";
import type { MailAccount, MailAction, MailCount, MailLabel, MailRow } from "@/lib/types";
import { mail } from "./api";
import { allIds } from "./format";

export const POLL_MS = 60_000;
export const UNDO_MS = 8_000;
const POLLED = ["INBOX", "SPAM", "DRAFT", "CATEGORY_PERSONAL", "CATEGORY_SOCIAL", "CATEGORY_PROMOTIONS", "CATEGORY_UPDATES", "CATEGORY_FORUMS"];
const INBOXISH = (f: string) => f === "INBOX" || f.startsWith("CATEGORY_");
export type Undo = { id: number; text: string; run: () => Promise<void> };

/** Does `action` take the row out of the list being shown? */
export function leavesList(action: MailAction, folder: string): boolean {
  if (action === "trash" || action === "spam" || action === "delete") return true;
  if (action === "archive") return INBOXISH(folder);
  return (action === "untrash" && folder === "TRASH") || (action === "notSpam" && folder === "SPAM");
}

const patchRows = (rows: MailRow[], ids: Set<string>, f: (r: MailRow) => MailRow) => rows.map((r) => (ids.has(r.id) ? f(r) : r));
const flag = (action: MailAction, r: MailRow): MailRow => {
  if (action === "read") return { ...r, unread: false };
  if (action === "unread") return { ...r, unread: true };
  if (action === "star") return { ...r, starred: true };
  if (action === "unstar") return { ...r, starred: false };
  return action === "important" ? { ...r, important: true } : r;
};

/** The state of the mailbox view: folder, search, one list page at a time, selection, counts, actions with undo. Polls only while mounted and visible. */
export function useMailbox(acct: MailAccount) {
  const toast = useToast();
  const p = acct.id;
  const [labels, setLabels] = useState<MailLabel[]>([]);
  const [counts, setCounts] = useState<Record<string, MailCount>>({});
  const [folder, setFolderState] = useState("INBOX");
  const [query, setQuery] = useState("");
  const [rows, setRows] = useState<MailRow[] | null>(null);
  const [next, setNext] = useState("");
  const [failed, setFailed] = useState(false);
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [undo, setUndo] = useState<Undo | null>(null);
  const seq = useRef(0), undoTimer = useRef<ReturnType<typeof setTimeout> | null>(null), snapshot = useRef("");

  const fetchPage = useCallback((f: string, q: string, page: string) => {
    if (f === "DRAFT" && !q) return mail.drafts(p, page);
    return mail.search(p, q && !["TRASH", "SPAM", "SENT"].includes(f) ? "ALL" : f, q, page);
  }, [p]);

  const reload = useCallback(async (f: string, q: string, quiet = false) => {
    const mine = ++seq.current;
    if (!quiet) { setRows(null); setFailed(false); setSelected(new Set()); }
    try {
      const page = await fetchPage(f, q, "");
      if (mine !== seq.current) return;
      setRows(page.threads); setNext(page.next); setFailed(false);
    } catch (e) {
      if (mine !== seq.current || quiet) return;
      setRows([]); setFailed(true); toast(e);
    }
  }, [fetchPage, toast]);

  const loadMore = useCallback(async () => {
    if (!next) return;
    const mine = seq.current;
    try {
      const page = await fetchPage(folder, query, next);
      if (mine !== seq.current) return;
      setRows((l) => [...(l ?? []), ...page.threads.filter((t) => !(l ?? []).some((x) => x.id === t.id))]);
      setNext(page.next);
    } catch (e) { toast(e); }
  }, [fetchPage, folder, query, next, toast]);

  const loadCounts = useCallback(async (ids?: string[]) => {
    if (p !== "google") return;
    try {
      const fresh = await mail.counts(p, ids);
      setCounts((c) => ({ ...c, ...fresh }));
      return fresh;
    } catch { return undefined; }                          // counts are decoration: a failure here must not shout
  }, [p]);

  const loadLabels = useCallback(() => (p === "google" ? mail.labels(p).then(setLabels).catch(toast) : Promise.resolve(setLabels([{ id: "INBOX", name: "Inbox", kind: "folder", color: "" }]))), [p, toast]);

  useEffect(() => { void loadLabels().then(() => loadCounts()); }, [loadLabels, loadCounts]);
  useEffect(() => { void reload(folder, query); }, [reload, folder, query]);

  // ---- polling: only while this page is mounted AND the window is visible; one cheap counts call, a list refresh only when something changed
  useEffect(() => {
    if (p !== "google") return;
    let timer: ReturnType<typeof setInterval> | null = null;
    const tick = async () => {
      const fresh = await loadCounts(POLLED);
      const key = JSON.stringify(fresh?.[folder] ?? null);
      if (fresh && snapshot.current && key !== snapshot.current && !query) void reload(folder, query, true);
      if (fresh) snapshot.current = key;
    };
    const start = () => { if (!timer && document.visibilityState === "visible") timer = setInterval(() => void tick(), POLL_MS); };
    const stop = () => { if (timer) { clearInterval(timer); timer = null; } };
    const onVis = () => { if (document.visibilityState === "visible") { start(); void tick(); } else stop(); };
    snapshot.current = JSON.stringify(counts[folder] ?? null);
    start();
    document.addEventListener("visibilitychange", onVis);
    return () => { stop(); document.removeEventListener("visibilitychange", onVis); };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [p, folder, query, loadCounts, reload]);

  useEffect(() => () => { if (undoTimer.current) clearTimeout(undoTimer.current); }, []);

  const offerUndo = useCallback((text: string, run: () => Promise<void>) => {
    if (undoTimer.current) clearTimeout(undoTimer.current);
    const item = { id: Date.now(), text, run };
    setUndo(item);
    undoTimer.current = setTimeout(() => setUndo((u) => (u?.id === item.id ? null : u)), UNDO_MS);
  }, []);
  const clearUndo = useCallback(() => { if (undoTimer.current) clearTimeout(undoTimer.current); setUndo(null); }, []);

  const act = useCallback(async (action: MailAction, targets: MailRow[], opts: { silent?: boolean } = {}) => {
    if (!targets.length) return;
    const ids = allIds(targets), rowIds = new Set(targets.map((t) => t.id));
    const before = rows;
    setRows((l) => (l ? (leavesList(action, folder) ? l.filter((r) => !rowIds.has(r.id)) : patchRows(l, rowIds, (r) => flag(action, r))) : l));
    if (leavesList(action, folder)) setSelected(new Set());
    try {
      await mail.action(p, action, ids);
    } catch (e) { setRows(before); toast(e); return; }
    void loadCounts(POLLED);
    const inbox = targets.filter((t) => t.labels.includes("INBOX"));
    const verb: Partial<Record<MailAction, [string, () => Promise<void>]>> = {
      archive: ["Archived", async () => { await mail.action(p, "unarchive", ids); }],
      trash: ["Moved to trash", async () => { await mail.action(p, "untrash", ids); if (inbox.length) await mail.action(p, "unarchive", allIds(inbox)); }],
      spam: ["Reported as spam", async () => { await mail.action(p, "notSpam", ids); }],
    };
    const v = verb[action];
    if (v && !opts.silent) offerUndo(`${v[0]}${targets.length > 1 ? ` (${targets.length})` : ""}`, async () => { await v[1](); await reload(folder, query, true); void loadCounts(POLLED); });
  }, [rows, folder, query, p, toast, loadCounts, offerUndo, reload]);

  const relabel = useCallback(async (targets: MailRow[], add: string[], remove: string[]) => {
    const rowIds = new Set(targets.map((t) => t.id));
    try { await mail.modify(p, allIds(targets), add, remove); } catch (e) { toast(e); return; }
    setRows((l) => (l ? patchRows(l, rowIds, (r) => ({ ...r, labels: [...r.labels.filter((x) => !remove.includes(x)), ...add.filter((x) => !r.labels.includes(x))] })) : l));
    if (folder !== "INBOX" && remove.includes(folder)) setRows((l) => (l ? l.filter((r) => !rowIds.has(r.id)) : l));
    void loadCounts();
  }, [p, folder, toast, loadCounts]);

  const setFolder = useCallback((f: string) => { setQuery(""); setFolderState(f); }, []);
  const toggle = useCallback((id: string) => setSelected((s) => { const n = new Set(s); if (n.has(id)) n.delete(id); else n.add(id); return n; }), []);

  return { labels, counts, folder, setFolder, query, setQuery, rows, setRows, next, failed, selected, setSelected, toggle, undo, clearUndo, offerUndo,
    reload: () => reload(folder, query), quietReload: () => reload(folder, query, true), loadMore, loadLabels, loadCounts, act, relabel };
}
