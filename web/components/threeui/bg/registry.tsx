"use client";
import { lazy, type ComponentType, type LazyExoticComponent } from "react";

export type AnimatedBg = { id: string; name: string; swatch: string; Component: LazyExoticComponent<ComponentType<Record<string, unknown>>> };

const pick = <T extends Record<string, unknown>>(load: () => Promise<T>, name: string) =>
  lazy(() => load().then((m) => ({ default: m[name] as ComponentType<Record<string, unknown>> })));

/** Animated backgrounds: NOVA's own water, then ThreeUI Community ones (MIT). ids must match core/backgrounds.py ANIMATED. */
export const ANIMATED: AnimatedBg[] = [
  { id: "nova-water", name: "Rose water", swatch: "radial-gradient(circle at 50% 45%,#bff3ff 0,#1d6f95 12%,#06202f 45%,#03080d)", Component: pick(() => import("./nova-water/NovaWater"), "NovaWater") },
  { id: "bell-field", name: "Bell field", swatch: "linear-gradient(135deg,#0b1f1b,#1d4d43)", Component: pick(() => import("./bell-field/BellFieldBackground"), "BellFieldBackground") },
  { id: "liquid-form", name: "Liquid form", swatch: "linear-gradient(135deg,#1a1033,#5b3df5)", Component: pick(() => import("./liquid-form/LiquidFormBackground"), "LiquidFormBackground") },
  { id: "ribbon-field", name: "Ribbon field", swatch: "linear-gradient(135deg,#1c1030,#c0408a)", Component: pick(() => import("./ribbon-field/RibbonFieldBackground"), "RibbonFieldBackground") },
  { id: "stream-convergence", name: "Stream convergence", swatch: "linear-gradient(135deg,#071a2a,#2a8fd0)", Component: pick(() => import("./stream-convergence/StreamConvergenceBackground"), "StreamConvergenceBackground") },
  { id: "condensation", name: "Condensation", swatch: "linear-gradient(135deg,#10161c,#4b6a80)", Component: pick(() => import("./condensation/CondensationBackground"), "CondensationBackground") },
  { id: "energy-orb", name: "Energy orb", swatch: "linear-gradient(135deg,#06080f,#3d6bff)", Component: pick(() => import("./energy-orb/EnergyOrb"), "EnergyOrb") },
  { id: "crt-terminal", name: "CRT terminal", swatch: "linear-gradient(135deg,#031006,#1f9d3a)", Component: pick(() => import("./crt/CrtBackground"), "CrtBackground") },
  { id: "generative-tree", name: "Generative tree", swatch: "linear-gradient(135deg,#17110c,#b9774a)", Component: pick(() => import("./generative-tree/GenerativeTree"), "GenerativeTree") },
  { id: "flow-field", name: "Flow field", swatch: "linear-gradient(135deg,#000,#304060)", Component: pick(() => import("./flow-field/FlowFieldBackground"), "FlowFieldBackground") },
];
