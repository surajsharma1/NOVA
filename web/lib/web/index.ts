// The web edition's stand-in for the Python engine: `api(method, payload)` is answered here from mock data held in the browser.
import { handlers as hero } from "./handlers/hero";
import { handlers as desk } from "./handlers/desk";
import { handlers as system } from "./handlers/system";
import type { Handlers } from "./store";

const all: Handlers = { ...system, ...desk, ...hero };

export async function webApi<T>(method: string, payload: object): Promise<T> {
  await new Promise((r) => setTimeout(r, 40));            // feels like a real round trip
  const h = all[method];
  if (h) return (await h(payload)) as T;
  console.info(`[web demo] no mock for ${method}`);
  return (method.endsWith(".list") ? [] : {}) as T;       // unknown calls get an empty answer instead of an error
}
