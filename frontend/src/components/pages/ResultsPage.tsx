"use client";
import { useStore } from "@/lib/store";
import { api } from "@/lib/api";
import { formatValue } from "@/lib/colormap";

export function ResultsPage() {
  const { summary, runs, activeRunId, loadRun, refreshRuns, project, set } = useStore();
  const pw = summary?.per_wafer ?? [];
  const d = summary?.diagnostics;
  return (
    <div className="page" data-testid="page-results">
      <div className="panel wide"><h3>Runs</h3>
        {runs.length === 0 ? <div className="note">No runs yet.</div> : (
          <table className="kv" data-testid="runs-table"><thead><tr><th>Run</th><th>Created</th><th>Status</th><th>Mean [nm]</th><th>CV [%]</th><th /></tr></thead><tbody>
            {[...runs].reverse().map((r) => (
              <tr key={r.id} style={r.id === activeRunId ? { background: "#1b3157" } : undefined}>
                <td>{r.id}{r.label ? ` (${r.label})` : ""}</td><td>{r.created}</td><td>{r.status}</td>
                <td>{formatValue(r.summary?.mean_thickness_nm, 4)}</td><td>{formatValue(r.summary?.uniformity_cv_pct, 3)}</td>
                <td><button className="btn small" disabled={r.status !== "completed"} onClick={() => loadRun(r.id)}>Load</button>{" "}
                  <button className="btn small" onClick={async () => { await api.deleteRun(project!.id, r.id); await refreshRuns(); if (r.id === activeRunId) set({ activeRunId: null, summary: null, plots: null }); }}>Delete</button></td>
              </tr>))}
          </tbody></table>)}
      </div>
      {summary && <>
        <div className="panel wide"><h3>Per-wafer results</h3>
          <table className="kv" data-testid="wafer-table"><thead><tr><th>Wafer</th><th>z [mm]</th><th>T mean [K]</th><th>Front mean [nm]</th><th>Front WIWNU CV [%]</th><th>Back mean [nm]</th><th>Back WIWNU CV [%]</th></tr></thead><tbody>
            {pw.map((w) => (
              <tr key={w.id}><td>{w.index}</td><td>{(w.z_m * 1e3).toFixed(1)}</td><td>{w.T_mean_K.toFixed(1)}</td><td>{w.front.mean.toFixed(2)}</td><td>{w.front.cv_pct.toFixed(3)}</td><td>{w.back.mean.toFixed(2)}</td><td>{w.back.cv_pct.toFixed(3)}</td></tr>))}
          </tbody></table></div>
        <div className="panel"><h3>Summary metrics</h3>
          <table className="kv"><tbody>{Object.entries(summary.summary).filter(([, v]) => typeof v === "number").map(([k, v]) => <tr key={k}><td>{k}</td><td>{formatValue(v as number, 5)}</td></tr>)}</tbody></table>
          <div className="note" style={{ marginTop: 6 }}>{summary.summary.uniformity_definition}</div></div>
        <div className="panel"><h3>Solver diagnostics</h3>
          <table className="kv" data-testid="diagnostics"><tbody>
            <tr><td>Mass balance rel. error</td><td>{formatValue(d?.mass_balance?.relative_error, 3)}</td></tr>
            <tr><td>Gap flux balance err</td><td>{formatValue(d?.gap_balance_err, 3)}</td></tr>
            <tr><td>Zone setpoints [K]</td><td>{(d?.zone_setpoints_K ?? []).map((x: number) => x.toFixed(1)).join(", ")}</td></tr>
            <tr><td>Wall heat flow [W]</td><td>{JSON.stringify(d?.thermal_boundary_heat_flow_W)}</td></tr>
            <tr><td>Time step Δt / steps</td><td>{formatValue(summary.meta.dt_s, 4)} s / {summary.meta.n_steps}</td></tr>
            <tr><td>Config hash</td><td className="note">{summary.meta.config_hash}</td></tr></tbody></table>
          {(summary.meta.warnings ?? []).map((w: string, i: number) => <div className="stale" key={i}>{w}</div>)}
        </div>
      </>}
    </div>
  );
}
