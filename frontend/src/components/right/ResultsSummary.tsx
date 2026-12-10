"use client";
import { useStore } from "@/lib/store";
import { formatValue } from "@/lib/colormap";

export function ResultsSummary() {
  const s = useStore((st) => st.summary?.summary);
  const stale = useStore((st) => st.stale);
  const Tile = ({ k, v, u }: { k: string; v: string; u: string }) => <div className="tile" data-testid={`tile-${k.replace(/\W+/g, "-").toLowerCase()}`}><small>{k}</small><b>{v} <span>{u}</span></b></div>;
  return (
    <div className="panel" data-testid="results-summary">
      <h3>Results Summary {stale && <span className="pill warn">stale</span>}</h3>
      <div className="tiles">
        <Tile k="Mean Thickness" v={s ? formatValue(s.mean_thickness_nm, 4) : "—"} u="nm" />
        <Tile k="Uniformity (CV)" v={s ? formatValue(s.uniformity_cv_pct, 3) : "—"} u="%" />
        <Tile k="Deposition Rate" v={s ? formatValue(s.deposition_rate_nm_min, 3) : "—"} u="nm/min" />
        <Tile k="Simulation Time" v={s ? formatValue(s.simulation_time_s, 4) : "—"} u="s" />
      </div>
      {s && <div className="note" style={{ marginTop: 6 }} title={s.uniformity_definition}>Uniformity = total CV over all wafer faces (area-weighted). WIWNU {formatValue(s.wiwnu_cv_mean_pct, 3)}% · WTWNU {formatValue(s.wtwnu_cv_pct, 3)}% · depletion {formatValue(s.precursor_depletion_pct, 3)}%</div>}
      {!s && <div className="note" style={{ marginTop: 6 }}>No results yet — press Run.</div>}
    </div>
  );
}
