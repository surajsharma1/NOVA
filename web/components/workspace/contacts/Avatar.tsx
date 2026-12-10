"use client";
import { useState } from "react";
import type { ContactFull } from "@/lib/workspace";
import { hue, initials, label } from "./util";

/** The contact's photo when it has one (and it loads), otherwise coloured initials. */
export function Avatar({ c, size = 36 }: { c: ContactFull; size?: number }) {
  const [broken, setBroken] = useState(false);
  const box = { width: size, height: size, fontSize: size * 0.38 };
  if (c.photo && !broken) {
    // eslint-disable-next-line @next/next/no-img-element
    return <img src={c.photo} alt="" referrerPolicy="no-referrer" onError={() => setBroken(true)} style={box} className="shrink-0 rounded-full object-cover" />;
  }
  return <span aria-hidden style={{ ...box, background: `linear-gradient(135deg,hsl(${hue(label(c))} 60% 45%),hsl(${hue(label(c))} 60% 30%))` }}
    className="grid shrink-0 place-items-center rounded-full font-semibold text-white">{initials(c)}</span>;
}
