"use client";
import { useMemo } from "react";
import { useStore } from "@/lib/store";
import { formatValue } from "@/lib/colormap";
import { Plot, PlotPanel, Empty, axisStyle } from "./Plot";

const FLOOR = 1e-17;
export function ConvergencePanel({ className = "span2" }: { className?: string }) {
  const conv = useStore((s) => s.plots?.convergence);
  const data = useMemo(() => {
    if (!conv) return [];
    const mk = (rows: number[][], name: string, color: string) => ({
      x: rows.map((_, i) => i + 1), y: rows.map((r) => Math.max(r[2], FLOOR)), type: "scatter", mode: "lines", name, line: { color, width: 1.5 },
      customdata: rows.map((r) => [r[0], r[1]]), hovertemplate: "step %{customdata[0]}, iter %{customdata[1]}<br>residual %{y:.2e}<extra>" + name + "</extra>",
    });
    return [mk(conv.energy_picard, "Energy (Picard, thermal k(T))", "#ef4444"), mk(conv.flow_species_coupling, "Flow–species coupling", "#22c55e")];
  }, [conv]);
  return (
    <PlotPanel title="Solver Convergence" className={className} testId="panel-convergence">
      {conv ? <>
        <Plot testId="plot-convergence" data={data} layout={{ yaxis: { type: "log", title: "Residual", ...axisStyle, exponentformat: "power" }, xaxis: { title: "Iterations (cumulative, all time steps)", ...axisStyle }, legend: { orientation: "h", y: 1.14, font: { size: 10 } }, margin: { l: 56, r: 8, t: 24, b: 36 } }} />
        <div className="note" style={{ position: "absolute", right: 6, top: 0, fontSize: 10.5 }} data-testid="conv-diag">gap flux balance {formatValue(conv.gap_flux_balance, 2)} · mass balance {formatValue(conv.mass_balance_rel_error, 2)}</div>
      </> : <Empty />}
    </PlotPanel>
  );
}
