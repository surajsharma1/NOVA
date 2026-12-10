"use client";
import type { HTMLMotionProps } from "framer-motion";

const kinds = {
  primary: "glass-accent",
  ghost: "metal-lite",
  danger: "glass-danger",
};

/* Every button is a static pane of real-looking glass (lib/glassFx.ts adds the refraction to elements with the `lg` class): primary and
   danger just tint it. Nothing moves on hover or press. */
export function Button({ kind = "ghost", className = "", children, onClick, disabled, type, ...p }: HTMLMotionProps<"button"> & { kind?: keyof typeof kinds }) {
  return (
    <button type={type ?? "button"} disabled={disabled} onClick={onClick as unknown as React.MouseEventHandler<HTMLButtonElement>}
      className={`lg h-10 cursor-pointer px-5 text-[14px] font-medium disabled:cursor-default disabled:opacity-45 rounded-full ${kinds[kind]} ${className}`}
      {...(p as unknown as React.ButtonHTMLAttributes<HTMLButtonElement>)}>{children as React.ReactNode}</button>
  );
}
