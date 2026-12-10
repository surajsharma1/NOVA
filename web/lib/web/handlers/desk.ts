// "Everyday apps" mock engine: meetings and recordings, music, mail, workspace (calendar, tasks, files...), projects and web apps.
import type { Handlers } from "../store";
import { mailHandlers } from "./desk/mail";
import { meetingHandlers } from "./desk/meeting";
import { musicHandlers } from "./desk/music";
import { projectHandlers } from "./desk/projects";
import { workspaceHandlers } from "./desk/workspace";
import { handlers as wsCalendar } from "./desk/wsCalendar";
import { handlers as wsTasks } from "./desk/wsTasks";
import { handlers as wsContacts } from "./desk/wsContacts";
import { handlers as wsFiles } from "./desk/wsFiles";

export const handlers: Handlers = { ...meetingHandlers, ...musicHandlers, ...mailHandlers, ...workspaceHandlers, ...projectHandlers,
  // the Google-workspace feature areas (calendar, tasks, contacts, drive/docs/sheets) override the basic versions above
  ...wsCalendar, ...wsTasks, ...wsContacts, ...wsFiles };
