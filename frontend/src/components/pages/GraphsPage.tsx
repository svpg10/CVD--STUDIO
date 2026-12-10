"use client";
import { useMemo } from "react";
import { useStore } from "@/lib/store";
import { Plot, PlotPanel, Empty, axisStyle } from "../charts/Plot";
import { RadialPanel } from "../charts/RadialPanel";
import { GrowthPanel } from "../charts/GrowthPanel";
import { ConvergencePanel } from "../charts/ConvergencePanel";
import { SweepPanel } from "../charts/SweepPanel";
import { TempSlicePanel } from "../charts/TempSlicePanel";
import { ThicknessPanel } from "../charts/ThicknessPanel";

export function GraphsPage() {
  const w2w = useStore((s) => s.plots?.wafer_to_wafer);
  const data = useMemo(() => !w2w ? [] : [
    { x: w2w.index, y: w2w.mean_front_nm, type: "bar", name: "front", marker: { color: "#3b82f6" } },
    { x: w2w.index, y: w2w.mean_back_nm, type: "bar", name: "back", marker: { color: "#f59e0b" } },
  ], [w2w]);
  const dl = () => {
    const p = useStore.getState().plots;
    if (!p) return;
    const rows = ["wafer,face,r_mm,thickness_nm"];
    for (const [k, w] of Object.entries<any>(p.wafers)) {
      w.r_mm.forEach((r: number, i: number) => { rows.push(`${k},front,${r},${w.front_nm[i]}`); rows.push(`${k},back,${r},${w.back_nm[i]}`); });
    }
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob([rows.join("\n")], { type: "text/csv" }));
    a.download = "thickness_profiles.csv"; a.click();
  };
  const tall = (el: React.ReactNode, cls = "") => <div className={`tall ${cls}`} style={{ height: 380, display: "flex", flexDirection: "column" }}>{el}</div>;
  return (
    <div className="page" data-testid="page-graphs">
      <div className="panel wide" style={{ display: "flex", justifyContent: "space-between" }}><span className="note">Select wafers in the model tree to compare them in the radial / growth plots (default: first, middle, last).</span>
        <button className="btn small" data-testid="csv" disabled={!w2w} onClick={dl}>Export thickness CSV</button></div>
      {tall(<ThicknessPanel />)}
      {tall(<RadialPanel />)}
      {tall(<PlotPanel title="Wafer-to-wafer mean thickness" testId="panel-w2w">{w2w ? <Plot data={data} layout={{ barmode: "group", xaxis: { title: "Wafer #", ...axisStyle, dtick: 1 }, yaxis: { title: "Mean thickness (nm)", ...axisStyle }, legend: { orientation: "h", y: 1.12 }, margin: { l: 52, r: 8, t: 24, b: 36 } }} /> : <Empty />}</PlotPanel>)}
      {tall(<GrowthPanel />)}
      {tall(<TempSlicePanel />)}
      {tall(<SweepPanel />)}
      {tall(<ConvergencePanel className="" />, "wide")}
    </div>
  );
}
