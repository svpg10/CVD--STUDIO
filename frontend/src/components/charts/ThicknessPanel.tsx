"use client";
import { useMemo, useState } from "react";
import { useStore } from "@/lib/store";
import { plotlyColorscale, formatValue } from "@/lib/colormap";
import { interp1 } from "@/lib/fieldSampling";
import { Plot, PlotPanel, Empty, axisStyle } from "./Plot";
import { useActiveWafer } from "./hooks";

/** Thickness map of a wafer face on a Cartesian grid built from the solver's radial profile (axisymmetric). */
export function waferGrid(r_mm: number[], vals: number[], n = 81) {
  const R = r_mm[r_mm.length - 1] + (r_mm[1] - r_mm[0]) / 2;
  const xs = Array.from({ length: n }, (_, i) => -R + (2 * R * i) / (n - 1));
  const z = xs.map((y) => xs.map((x) => { const r = Math.hypot(x, y); return r > R ? null : interp1(r_mm, vals, r); }));
  return { xs, z, R };
}

export function ThicknessPanel() {
  const plots = useStore((s) => s.plots);
  const face = useStore((s) => s.thicknessFace);
  const set = useStore((s) => s.set);
  const w = useActiveWafer();
  const [mode, setMode] = useState<"2D" | "3D" | "Profile">("2D");
  const wm = plots?.wafers?.[`wafer_${w}`];
  const vals: number[] | undefined = wm ? (face === "front" ? wm.front_nm : wm.back_nm) : undefined;
  const st = wm ? (face === "front" ? wm.stats_front : wm.stats_back) : null;
  const { data, layout } = useMemo(() => {
    if (!wm || !vals) return { data: [], layout: {} };
    if (mode === "Profile") {
      const rs = [...wm.r_mm.map((x: number) => -x).reverse(), ...wm.r_mm];
      return {
        data: [{ x: rs, y: [...vals].reverse().concat(vals), type: "scatter", mode: "lines", line: { color: "#3b82f6" }, name: `Wafer ${w}` }],
        layout: { xaxis: { title: "Radius (mm)", ...axisStyle }, yaxis: { title: "Thickness (nm)", ...axisStyle }, showlegend: false },
      };
    }
    const g = waferGrid(wm.r_mm, vals);
    if (mode === "3D") {
      return {
        data: [{ type: "surface", x: g.xs, y: g.xs, z: g.z, colorscale: plotlyColorscale(), showscale: false }],
        layout: { margin: { l: 0, r: 0, t: 0, b: 0 }, scene: { aspectmode: "manual", aspectratio: { x: 1, y: 1, z: 0.45 }, xaxis: { title: "x mm" }, yaxis: { title: "y mm" }, zaxis: { title: "nm" }, bgcolor: "rgba(0,0,0,0)" } },
      };
    }
    return {
      data: [{ type: "heatmap", x: g.xs, y: g.xs, z: g.z, colorscale: plotlyColorscale(), zsmooth: "best", colorbar: { thickness: 10, len: 0.9, tickfont: { size: 10 } }, hovertemplate: "x %{x:.1f} mm, y %{y:.1f} mm<br>%{z:.1f} nm<extra></extra>" }],
      layout: { margin: { l: 28, r: 4, t: 4, b: 24 }, xaxis: { ...axisStyle, showgrid: false, title: "" }, yaxis: { ...axisStyle, showgrid: false, scaleanchor: "x" } },
    };
  }, [wm, vals, mode, w]);
  return (
    <PlotPanel title={`Thickness (Wafer ${w})`} testId="panel-thickness"
      actions={<span style={{ display: "flex", gap: 4 }}>
        <span className="seg">{(["2D", "3D", "Profile"] as const).map((m) => <button key={m} className={mode === m ? "on" : ""} data-testid={`thk-${m}`} style={{ padding: "2px 8px", fontSize: 11 }} onClick={() => setMode(m)}>{m}</button>)}</span>
        <span className="seg">{(["front", "back"] as const).map((f) => <button key={f} className={face === f ? "on" : ""} style={{ padding: "2px 8px", fontSize: 11 }} onClick={() => set({ thicknessFace: f })}>{f}</button>)}</span>
      </span>}>
      {wm ? <><div style={{ position: "absolute", inset: "0 0 22px 0" }}><Plot data={data} layout={layout} testId="plot-thickness" /></div>
        <div className="note" style={{ position: "absolute", bottom: 0, left: 0, right: 0, display: "flex", justifyContent: "space-between" }} data-testid="thk-stats">
          <span>Mean {formatValue(st?.mean, 4)} nm</span><span>Min {formatValue(st?.min, 4)}</span><span>Max {formatValue(st?.max, 4)}</span><span>CV {formatValue(st?.cv_pct, 3)}%</span></div></>
        : <Empty />}
    </PlotPanel>
  );
}
