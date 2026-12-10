"use client";
import { useMemo } from "react";
import { useStore } from "@/lib/store";
import { Plot, PlotPanel, Empty, axisStyle } from "./Plot";
import { useSelectedWafers } from "./hooks";

const COLORS = ["#3b82f6", "#22c55e", "#ef4444", "#f59e0b", "#a855f7", "#14b8a6", "#ec4899", "#84cc16"];

export function wafersToShow(n: number, selected: number[]): number[] {
  if (selected.length) return selected.slice(0, 8);
  return Array.from(new Set([1, Math.max(1, Math.ceil(n / 2)), n]));
}

export function RadialPanel() {
  const plots = useStore((s) => s.plots);
  const face = useStore((s) => s.thicknessFace);
  const sel = useSelectedWafers();
  const n = plots ? Object.keys(plots.wafers).length : 0;
  const ws = wafersToShow(n, sel);
  const data = useMemo(() => !plots ? [] : ws.map((w, i) => {
    const wm = plots.wafers[`wafer_${w}`];
    const v: number[] = face === "front" ? wm.front_nm : wm.back_nm;
    return { x: [...wm.r_mm.map((x: number) => -x).reverse(), ...wm.r_mm], y: [...v].reverse().concat(v), type: "scatter", mode: "lines", name: `Wafer ${w}`, line: { color: COLORS[i % COLORS.length], width: 2 } };
  }), [plots, face, ws.join(",")]); // eslint-disable-line react-hooks/exhaustive-deps
  return (
    <PlotPanel title="Radial Thickness Profile" testId="panel-radial">
      {plots ? <Plot testId="plot-radial" data={data} layout={{ xaxis: { title: "Radius (mm)", ...axisStyle }, yaxis: { title: "Thickness (nm)", ...axisStyle }, legend: { orientation: "h", y: 1.12, font: { size: 10 } }, margin: { l: 52, r: 8, t: 22, b: 36 } }} /> : <Empty />}
    </PlotPanel>
  );
}
