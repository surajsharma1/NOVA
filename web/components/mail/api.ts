import { api } from "@/lib/bridge";
import type { MailAction, MailCount, MailDraft, MailLabel, MailMessage, MailPage, MailProvider, MailThread } from "@/lib/types";

/** Typed calls to the engine's mail.* methods. */
export const mail = {
  labels: (provider: MailProvider) => api<MailLabel[]>("mail.labels", { provider }),
  counts: (provider: MailProvider, ids?: string[]) => api<Record<string, MailCount>>("mail.unreadCounts", { provider, ...(ids ? { ids } : {}) }),
  search: (provider: MailProvider, label: string, query: string, page = "") => api<MailPage>("mail.search", { provider, label, query, page }),
  drafts: (provider: MailProvider, page = "") => api<MailPage>("mail.drafts", { provider, page }),
  thread: (provider: MailProvider, id: string) => api<MailThread>("mail.thread", { provider, id }),
  message: (provider: MailProvider, id: string, images = false) => api<MailMessage>("mail.get", { provider, id, images }),
  action: (provider: MailProvider, action: MailAction, ids: string[]) => api("mail.action", { provider, action, ids }),
  modify: (provider: MailProvider, ids: string[], add: string[], remove: string[]) => api("mail.modify", { provider, ids, add, remove }),
  createLabel: (provider: MailProvider, name: string) => api<MailLabel>("mail.labelCreate", { provider, name }),
  renameLabel: (provider: MailProvider, id: string, name: string) => api<MailLabel>("mail.labelRename", { provider, id, name }),
  deleteLabel: (provider: MailProvider, id: string) => api("mail.labelDelete", { provider, id }),
  context: (provider: MailProvider, id: string, mode: "reply" | "reply_all" | "forward") => api<MailDraft>("mail.context", { provider, id, mode }),
  send: (provider: MailProvider, draft: MailDraft) => api<{ id: string; threadId: string }>("mail.send", { provider, draft }),
  sendBasic: (provider: MailProvider, to: string, subject: string, body: string) => api("mail.send", { provider, to, subject, body }),
  saveDraft: (provider: MailProvider, draft: MailDraft) => api<{ draftId: string; id: string; threadId: string }>("mail.draftSave", { provider, draft }),
  getDraft: (provider: MailProvider, id: string) => api<MailDraft & { messageId: string }>("mail.draftGet", { provider, id }),
  deleteDraft: (provider: MailProvider, id: string) => api("mail.draftDelete", { provider, id }),
  saveAttachment: (provider: MailProvider, id: string, attachmentId: string, filename: string, partId: string, folder = "") =>
    api<{ path: string; name: string; size: number }>("mail.attachment", { provider, id, attachmentId, filename, partId, folder }),
  openSaved: (path: string) => api("mail.openSaved", { path }),
  openLink: (url: string) => api("mail.openLink", { url }),
  signature: () => api<{ signature: string }>("mail.signature"),
  setSignature: (signature: string) => api<{ signature: string }>("mail.setSignature", { signature }),
};
