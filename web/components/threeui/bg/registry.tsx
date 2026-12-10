"use client";
import { lazy, type ComponentType, type LazyExoticComponent } from "react";

export type AnimatedBg = { id: string; name: string; swatch: string; Component: LazyExoticComponent<ComponentType<Record<string, unknown>>> };

const pick = <T extends Record<string, unknown>>(load: () => Promise<T>, name: string) =>
  lazy(() => load().then((m) => ({ default: m[name] as ComponentType<Record<string, unknown>> })));

/** Animated backgrounds: three ThreeUI Community ones (MIT). ids must match core/backgrounds.py ANIMATED. */
export const ANIMATED: AnimatedBg[] = [
  { id: "ribbon-field", name: "Ribbon field", swatch: "linear-gradient(135deg,#1c1030,#c0408a)", Component: pick(() => import("./ribbon-field/RibbonFieldBackground"), "RibbonFieldBackground") },
  { id: "energy-orb", name: "Energy orb", swatch: "linear-gradient(135deg,#06080f,#3d6bff)", Component: pick(() => import("./energy-orb/EnergyOrb"), "EnergyOrb") },
  { id: "flow-field", name: "Flow field", swatch: "linear-gradient(135deg,#000,#304060)", Component: pick(() => import("./flow-field/FlowFieldBackground"), "FlowFieldBackground") },
];
