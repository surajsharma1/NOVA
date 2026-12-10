// "Hero" demo screens: Notes, Workflows and the Assistant. Each area lives in handlers/hero/.
import type { Handlers } from "../store";
import { assistantHandlers } from "./hero/assistant";
import { notesHandlers } from "./hero/notes";
import { workflowHandlers } from "./hero/workflows";

export const handlers: Handlers = { ...notesHandlers, ...workflowHandlers, ...assistantHandlers };
