"use client";
import { useStore } from "@/lib/store";

export function MaterialsPanel() {
  const db = useStore((s) => s.materialsDb);
  const comps = useStore((s) => s.project!.assembly.components);
  const film = useStore((s) => s.project!.process.film_id);
  if (!db) return <div className="note">Loading…</div>;
  const sel = comps.filter((c) => c.selected);
  const used = new Set(sel.map((c) => c.material_id));
  return (
    <div className="tree" data-testid="materials-panel">
      {sel.length > 0 && <div className="note" style={{ marginBottom: 6 }}>Selected: {sel.map((c) => `${c.name} → ${c.material_id}`).slice(0, 4).join(", ")}</div>}
      <h4>Solids</h4>
      {Object.entries<any>(db.solids).map(([id, m]) => (
        <div key={id} className="panel" style={{ marginBottom: 6, padding: 8, borderColor: used.has(id) ? "var(--accent2)" : undefined }} data-testid={`mat-${id}`}>
          <b>{m.name}</b> <span className={`pill ${m.confidence === "high" ? "good" : "warn"}`}>{m.confidence}</span>
          <div className="note">ρ = {m.rho ?? "—"} kg/m³ · ε = {m.emissivity ?? "—"}{m.used_by_solver ? " · used by solver" : " · display only"}</div>
          <div className="note">{m.source}</div>
        </div>
      ))}
      <h4>Gases</h4>
      {Object.entries<any>(db.gases).map(([id, g]) => (
        <div key={id} className="panel" style={{ marginBottom: 6, padding: 8 }}><b>{id}</b> <span className="note">M = {(g.M * 1e3).toFixed(3)} g/mol · σ = {g.sigma} Å · ε/k = {g.eps_k} K</span></div>
      ))}
      <h4>Film chemistry</h4>
      {Object.entries<any>(db.films).map(([id, f]) => (
        <div key={id} className="panel" style={{ marginBottom: 6, padding: 8, borderColor: id === film ? "var(--accent2)" : undefined }}>
          <b>{f.name}</b> {id === film && <span className="pill good">active</span>} <span className={`pill ${f.kinetics_confidence === "calibration" ? "warn" : ""}`}>{f.kinetics_confidence}</span>
          <div className="note">A = {Number(f.A).toExponential(2)} m/s · Ea = {(f.Ea / 1000).toFixed(0)} kJ/mol · order {f.order}</div>
          <div className="note">{f.kinetics_source}</div>
          <div className="note">{f.limitations}</div>
        </div>
      ))}
    </div>
  );
}
