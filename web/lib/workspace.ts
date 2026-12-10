"use client";
import { useCallback, useEffect, useState } from "react";
import { api } from "@/lib/bridge";
import { useToast } from "@/lib/toast";

export type AcctId = "google" | "microsoft";
export type Account = { id: AcctId; name: string; configured: boolean; connected: boolean; email: string; needsReconnect: boolean };
export type CalEvent = { id: string; title: string; start: string; end: string; allDay: boolean; location: string };
export type Task = { id: string; title: string; done: boolean; due: string };
export type Contact = { id: string; name: string; email: string; phone: string };
export type FileRow = { id: string; name: string; kind: "folder" | "doc" | "sheet" | "slides" | "file"; isFolder: boolean; modified: string; size: number; link: string };

export function useAccounts() {
  const toast = useToast();
  const [accts, setAccts] = useState<Account[] | null>(null);
  const refresh = useCallback(() => api<Account[]>("mail.status").then(setAccts).catch(toast), [toast]);
  useEffect(() => { void refresh(); }, [refresh]);
  return { accts, refresh };
}

export const dayKey = (iso: string) => (iso.length === 10 ? iso : new Date(iso).toLocaleDateString("en-CA"));
export const clock = (iso: string) => (iso.length === 10 ? "All day" : new Date(iso).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }));
export const dayLabel = (key: string) => new Date(`${key}T12:00:00`).toLocaleDateString([], { weekday: "long", day: "numeric", month: "short" });
export const bytes = (n: number) => (n > 1048576 ? `${(n / 1048576).toFixed(1)} MB` : n > 1024 ? `${Math.round(n / 1024)} KB` : n ? `${n} B` : "");

/** Google Tasks in full (api: tasks.*). `parent` is "" for a top-level task; starred is kept as a title marker on Google (see core/ws_tasks.py). */
export type TaskList = { id: string; title: string; default: boolean };
export type WsTask = { id: string; title: string; done: boolean; due: string; notes: string; parent: string; position: string; starred: boolean; completed: string; listId: string };

// ---- contacts (full Google People shape; `Contact` above is the older summary)
export type ContactValue = { value: string; type: string };
export type ContactFull = Contact & {
  etag: string; first: string; last: string; photo: string; emails: ContactValue[]; phones: ContactValue[]; websites: ContactValue[]; addresses: ContactValue[];
  org: string; title: string; birthday: string; notes: string; labels: string[]; starred: boolean;
};
export type ContactLabel = { id: string; name: string; count: number; system: boolean };
export type ContactFields = Partial<Pick<ContactFull, "first" | "last" | "org" | "title" | "birthday" | "notes" | "etag">> &
  { emails?: ContactValue[]; phones?: ContactValue[]; websites?: ContactValue[]; addresses?: ContactValue[] };

// ---- calendar in full (api: cal.*; core/ws_calendar.py)
export type Attendee = { email: string; name: string; status: "accepted" | "declined" | "tentative" | "needsAction"; self: boolean; organizer: boolean; optional: boolean };
export type CalEventFull = CalEvent & {
  description: string; calendarId: string; colorId: string; meetLink: string; htmlLink: string; attendees: Attendee[]; myStatus: string; recurring: boolean;
  recurringEventId: string; reminders: number[]; remindersDefault: boolean; organizer: string; timeZone: string; status: string;
};
export type CalendarInfo = { id: string; name: string; color: string; primary: boolean; accessRole: string; timeZone: string; selected: boolean; canWrite: boolean };
export type CalRepeat = { freq: "daily" | "weekly" | "monthly" | "yearly"; interval?: number; days?: string[]; until?: string; count?: number };
/** Fields accepted by cal.create / cal.update (update sends only what changed; scope "all" edits a whole recurring series). */
export type CalEventInput = {
  title: string; start: string; end: string; allDay: boolean; location: string; description: string; attendees: string[]; reminders: number[]; colorId: string;
  calendarId: string; timeZone: string; meet: boolean; repeat?: CalRepeat;
};

// ---- Drive (extended rows from files.list / files.get)
export type DriveScope = "mydrive" | "shared" | "recent" | "starred" | "trash";
export type DriveFile = FileRow & { mime?: string; starred?: boolean; shared?: boolean; trashed?: boolean; parent?: string; thumbnail?: string; owner?: string };
export type DriveDetails = DriveFile & { location: string; created: string; description: string; modifiedBy: string; canEdit: boolean; exports: string[] };
export type DrivePerson = { id: string; type: string; role: string; email: string; name: string };
export type DrivePermissions = { people: DrivePerson[]; general: "restricted" | "anyone"; generalRole: string; link: string };
