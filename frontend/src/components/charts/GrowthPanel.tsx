"use client";
import { useMemo } from "react";
import { useStore } from "@/lib/store";
import { formatValue } from "@/lib/colormap";
import { Plot, PlotPanel, Empty, axisStyle } from "./Plot";
import { useSelectedWafers } from "./hooks";
import { wafersToShow } from "./RadialPanel";

export function GrowthPanel() {
  const plots = useStore((s) => s.plots);
  const summary = useStore((s) => s.summary);
  const timeIndex = useStore((s) => s.timeIndex);
  const sel = useSelectedWafers();
  const g = plots?.growth;
  const n = plots ? Object.keys(plots.wafers).length : 0;
  const ws = sel.length ? sel.slice(0, 6) : [];
  const data = useMemo(() => {
    if (!g) return [];
    const out: any[] = [{ x: g.t_s, y: g.stack_mean_nm, type: "scatter", mode: "lines+markers", name: "Stack mean", line: { color: "#3b82f6", width: 2 }, marker: { size: 4 } }];
    for (const w of ws) out.push({ x: g.t_s, y: g.per_wafer_nm[`wafer_${w}`], type: "scatter", mode: "lines", name: `Wafer ${w}`, line: { width: 1.5, dash: "dot" } });
    return out;
  }, [g, ws.join(",")]); // eslint-disable-line react-hooks/exhaustive-deps
  const tnow = g && timeIndex >= 0 && timeIndex < g.t_s.length ? g.t_s[timeIndex] : null;
  const layout = useMemo(() => ({
    xaxis: { title: "Time (s)", ...axisStyle }, yaxis: { title: "Thickness (nm)", ...axisStyle }, showlegend: ws.length > 0, legend: { orientation: "h", y: 1.12, font: { size: 10 } },
    margin: { l: 52, r: 8, t: 22, b: 36 },
    shapes: tnow !== null ? [{ type: "line", x0: tnow, x1: tnow, yref: "paper", y0: 0, y1: 1, line: { color: "#fff", width: 1, dash: "dash" } }] : [],
  }), [tnow, ws.length]);
  void n;
  return (
    <PlotPanel title="Film Growth vs Time" testId="panel-growth">
      {g ? <>
        <Plot testId="plot-growth" data={data} layout={layout} />
        <div className="tile" style={{ position: "absolute", right: 8, bottom: 40, padding: "4px 10px" }}><small>Final Thickness</small><b>{formatValue(summary?.summary.mean_thickness_nm, 4)} nm</b></div>
      </> : <Empty />}
    </PlotPanel>
  );
}
