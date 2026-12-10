"use client";
import { useStore } from "@/lib/store";

/** 1-based wafer index driving the single-wafer charts: first selected wafer, else the first wafer. */
export function useActiveWafer(): number {
  return useStore((s) => {
    const w = s.project?.assembly.components.find((c) => c.kind === "wafer" && c.selected);
    return w?.index ?? 1;
  });
}
export function useSelectedWafers(): number[] {
  const comps = useStore((s) => s.project?.assembly.components);
  return (comps ?? []).filter((c) => c.kind === "wafer" && c.selected && c.index !== null).map((c) => c.index as number);
}
