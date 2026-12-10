"use client";
import { useEffect, useState } from "react";
import { useStore } from "@/lib/store";
import { api } from "@/lib/api";
import { NumField } from "../ui/NumField";
import { PhysicsForm } from "./PhysicsForm";
import { formatValue } from "@/lib/colormap";

export function PhysicsPage() {
  const { project, patchConfig } = useStore();
  const [docs, setDocs] = useState<any>(null);
  const [gp, setGp] = useState<any>(null);
  const [x, setX] = useState(0.25);
  useEffect(() => { api.physicsDocs().then(setDocs).catch(() => {}); }, []);
  useEffect(() => { if (project) api.gasProps(project.process.temperature_K, project.process.pressure_Pa, x).then(setGp).catch(() => {}); }, [project?.process.temperature_K, project?.process.pressure_Pa, x]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!project) return null;
  const s = project.solver;
  const sv = (k: string, label: string, min: number, max: number, int = false) => (
    <label><span>{label}</span><NumField testId={`solver-${k}`} width="100%" min={min} max={max} value={(s as any)[k]} onCommit={(v) => v !== null && patchConfig({ solver: { [k]: int ? Math.round(v) : v } })} /></label>
  );
  return (
    <div className="page" data-testid="page-physics">
      <div className="panel"><h3>Thermal & model configuration</h3><PhysicsForm /></div>
      <div className="panel"><h3>Solver settings</h3>
        <div className="form-grid">
          {sv("n_time_steps", "Time steps", 4, 2000, true)}{sv("radial_cells", "Radial cells per gap", 20, 2000, true)}
          {sv("picard_tol", "Picard tolerance", 1e-14, 1e-2)}{sv("picard_max_iter", "Picard max iterations", 2, 200, true)}
          {sv("coupling_tol", "Coupling tolerance", 1e-14, 1e-2)}{sv("coupling_max_iter", "Coupling max iterations", 2, 200, true)}
          {sv("checkpoint_every_steps", "Checkpoint every (steps)", 1, 1000, true)}{sv("n_snapshots", "Field snapshots", 2, 100, true)}
        </div>
        <div className="note" style={{ marginTop: 6 }}>Sweep grid: T {s.sweep_T_range_K.join("–")} K, P {s.sweep_P_range_Pa.join("–")} Pa, {s.sweep_n}×{s.sweep_n} points.</div>
      </div>
      <div className="panel"><h3>Gas properties at operating point</h3>
        <div className="row"><span>SiH₄ mole fraction (from flows: {formatValue(project.process.precursor_flow_sccm / (project.process.precursor_flow_sccm + project.process.carrier_flow_sccm), 3)})</span>
          <NumField width={80} min={0} max={1} value={x} onCommit={(v) => v !== null && setX(v)} /></div>
        {gp && <table className="kv" data-testid="gas-props"><tbody>
          <tr><td>T / P</td><td>{gp.T_K} K / {gp.P_Pa} Pa</td></tr>
          <tr><td>Viscosity μ</td><td>{formatValue(gp.mixture.mu, 4)} Pa·s</td></tr>
          <tr><td>Conductivity k</td><td>{formatValue(gp.mixture.k, 4)} W/m·K</td></tr>
          <tr><td>c<sub>p</sub> (mass)</td><td>{formatValue(gp.mixture.cp_mass, 5)} J/kg·K</td></tr>
          <tr><td>D(SiH₄ in mixture)</td><td>{formatValue(gp.D_SiH4_mix_m2_s, 4)} m²/s</td></tr>
          <tr><td>Mean free path</td><td>{formatValue(gp.mean_free_path_m * 1e6, 4)} µm</td></tr></tbody></table>}
      </div>
      <div className="panel wide"><h3>Equations & assumptions</h3>
        {docs && <>
          <div className="pill warn" style={{ marginBottom: 8 }}>{docs.solution_class}</div>
          {docs.equations.map((e: any, i: number) => <div key={i}><b>{e.module}</b><code className="eq">{e.equation}</code></div>)}
          <h4>Assumptions & limitations</h4><ul className="note">{docs.assumptions.map((a: string, i: number) => <li key={i}>{a}</li>)}</ul></>}
      </div>
    </div>
  );
}
