"use client";
import { useState } from "react";
import { useStore } from "@/lib/store";
import { formatValue } from "@/lib/colormap";
import { PlotPanel, Empty } from "./Plot";
import { NumField } from "../ui/NumField";

export function ProbePanel() {
  const { probeResult: p, probeAt, doProbe, activeRunId, set, probeMode } = useStore();
  const [r, setR] = useState<number | null>(null), [z, setZ] = useState<number | null>(null);
  const rows: [string, string][] = p ? [
    ["Position (r, z)", `(${formatValue(p.position_mm[0], 4)} mm, ${formatValue(p.position_mm[1], 4)} mm)`],
    ["Temperature", p.temperature_K === null ? "—" : `${formatValue(p.temperature_K, 5)} K`],
    ["Pressure", `${formatValue(p.pressure_Pa, 5)} Pa`],
    ["Precursor Conc.", `${formatValue(p.concentration_mol_m3, 3)} mol/m³`],
    ["Deposition Rate", `${formatValue(p.deposition_rate_nm_min, 4)} nm/min`],
    ["Film Thickness", `${formatValue(p.film_thickness_nm, 5)} nm`],
    ["Nearest wafer", `${p.nearest_wafer}`],
  ] : [];
  return (
    <PlotPanel title="Local Values (Probe)" testId="panel-probe"
      actions={<button className={`btn small${probeMode ? " primary" : ""}`} onClick={() => set({ probeMode: !probeMode, measureMode: false })}>{probeMode ? "Click in 3D…" : "Pick in 3D"}</button>}>
      {p ? (
        <div style={{ position: "absolute", inset: 0, overflow: "auto" }}>
          <table className="kv" data-testid="probe-table"><tbody>{rows.map(([k, v]) => <tr key={k}><td>{k}</td><td>{v}</td></tr>)}</tbody></table>
          <div className="row" style={{ margin: "6px 0 0" }}>
            <span className="note">r</span><NumField width={56} min={0} value={r ?? p.position_mm[0]} onCommit={setR} />
            <span className="note">z</span><NumField width={64} value={z ?? p.position_mm[1]} onCommit={setZ} />
            <button className="btn small" data-testid="probe-go" onClick={() => doProbe(r ?? p.position_mm[0], z ?? p.position_mm[1])}>Probe</button>
          </div>
          <div className="note" title={JSON.stringify(p.sources)} style={{ fontSize: 10.5, marginTop: 4 }}>T: {p.sources.temperature_K}</div>
        </div>
      ) : <Empty msg={activeRunId ? "Click a wafer or slice in Probe mode." : undefined} />}
      {probeAt && null}
    </PlotPanel>
  );
}
