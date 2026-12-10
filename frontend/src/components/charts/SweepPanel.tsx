"use client";
import { useMemo, useState } from "react";
import { useStore } from "@/lib/store";
import { plotlyColorscale } from "@/lib/colormap";
import { Plot, PlotPanel, Empty, axisStyle } from "./Plot";

const METRICS: Record<string, { label: string; key: string }> = {
  cv: { label: "Uniformity (CV %)", key: "cv_total_pct" }, wiwnu: { label: "WIWNU centre wafer (%)", key: "wiwnu_center_wafer_pct" },
  wtwnu: { label: "WTWNU (%)", key: "wtwnu_pct" }, rate: { label: "Rate (nm/min)", key: "rate_nm_min" },
};

export function SweepPanel() {
  const sweep = useStore((s) => s.plots?.sweep);
  const proc = useStore((s) => s.project!.process);
  const startRun = useStore((s) => s.startRun);
  const busy = useStore((s) => !!s.runStatus && ["running", "queued", "paused"].includes(s.runStatus.state));
  const hasRun = useStore((s) => !!s.summary);
  const [m, setM] = useState("cv");
  const data = useMemo(() => !sweep ? [] : [
    { type: "heatmap", x: sweep.T_K, y: sweep.P_Pa, z: sweep[METRICS[m].key], colorscale: plotlyColorscale(), zsmooth: "best", colorbar: { thickness: 10, len: 0.9, title: { text: METRICS[m].label.split(" ")[0], side: "top" }, tickfont: { size: 10 } }, hovertemplate: "T %{x} K, P %{y} Pa<br>%{z:.3g}<extra></extra>" },
    { type: "scatter", x: [proc.temperature_K], y: [proc.pressure_Pa], mode: "markers", marker: { color: "#fff", size: 9, line: { color: "#000", width: 1 } }, name: "operating point", hoverinfo: "name" },
  ], [sweep, m, proc.temperature_K, proc.pressure_Pa]);
  return (
    <PlotPanel title="Parameter Sweep (T vs P)" testId="panel-sweep"
      actions={<span style={{ display: "flex", gap: 4 }}>
        {sweep && <select style={{ padding: "2px 4px", fontSize: 11 }} value={m} onChange={(e) => setM(e.target.value)}>{Object.entries(METRICS).map(([k, v]) => <option key={k} value={k}>{v.label}</option>)}</select>}
        <button className="btn small" data-testid="run-sweep" disabled={busy} onClick={() => startRun({ sweep: true })}>Run sweep</button></span>}>
      {sweep ? <Plot testId="plot-sweep" data={data} layout={{ xaxis: { title: "Temperature (K)", ...axisStyle, showgrid: false }, yaxis: { title: "Pressure (Pa)", ...axisStyle, showgrid: false }, showlegend: false, margin: { l: 52, r: 4, t: 6, b: 36 } }} />
        : <Empty msg={hasRun ? "No sweep in this run. Press “Run sweep” (re-solves the full model at each T–P point)." : undefined} />}
    </PlotPanel>
  );
}
