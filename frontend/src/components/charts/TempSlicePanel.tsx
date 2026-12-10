"use client";
import { useEffect, useMemo } from "react";
import { useStore } from "@/lib/store";
import { plotlyColorscale } from "@/lib/colormap";
import { buildSampler } from "@/lib/fieldSampling";
import { useSceneModel } from "../viewport/useScene";
import { Plot, PlotPanel, Empty, axisStyle } from "./Plot";

export function TempSlicePanel() {
  const model = useSceneModel();
  const rid = useStore((s) => s.activeRunId);
  const ti = useStore((s) => s.timeIndex);
  const ensure = useStore((s) => s.ensureField);
  const field = useStore((s) => (rid ? s.fields[`${rid}|temperature|${ti}`] ?? null : null));
  const hasRun = useStore((s) => !!s.summary);
  useEffect(() => { if (hasRun) ensure("temperature"); }, [hasRun, rid, ti]); // eslint-disable-line react-hooks/exhaustive-deps
  const out = useMemo(() => {
    if (!field || !model) return null;
    const sampler = buildSampler(field, { ...model.ctx, twoD: false });
    if (!sampler) return null;
    const half = model.ctx.heaterOuter, L = model.ctx.tubeLength;
    const nx = 121, nz = 170;
    const xs = Array.from({ length: nx }, (_, i) => -half + (2 * half * i) / (nx - 1));
    const zs = Array.from({ length: nz }, (_, j) => (L * j) / (nz - 1));
    const z = zs.map((zz) => xs.map((x) => sampler(Math.abs(x), zz)));
    return { xs: xs.map((x) => x * 1e3), zs: zs.map((v) => v * 1e3), z };
  }, [field, model]);
  return (
    <PlotPanel title="Temperature Distribution (2D Slice)" testId="panel-temp">
      {out ? <Plot testId="plot-temp" data={[
        { type: "heatmap", x: out.xs, y: out.zs, z: out.z, colorscale: plotlyColorscale(), zsmooth: "best", colorbar: { thickness: 10, len: 0.9, title: { text: "K", side: "top" }, tickfont: { size: 10 } }, hovertemplate: "r %{x:.0f} mm, z %{y:.0f} mm<br>%{z:.1f} K<extra></extra>" },
        { type: "scatter", x: [0, 0], y: [out.zs[0], out.zs[out.zs.length - 1]], mode: "lines", line: { color: "#fff", dash: "dot", width: 1 }, hoverinfo: "skip", showlegend: false },
      ]} layout={{ xaxis: { title: "x (mm)", ...axisStyle, showgrid: false }, yaxis: { title: "z (mm)", ...axisStyle, showgrid: false }, margin: { l: 48, r: 4, t: 6, b: 36 } }} /> : <Empty msg={hasRun ? "Loading temperature field…" : undefined} />}
      {out && <div className="note" style={{ position: "absolute", left: 50, bottom: 38, fontSize: 10, color: "#fff9" }}>stack: FEM · tube/heater: setpoint BC</div>}
    </PlotPanel>
  );
}
