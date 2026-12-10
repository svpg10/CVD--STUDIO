"use client";
import { useStore } from "@/lib/store";
import { NumField } from "../ui/NumField";

export const PRESETS: Record<string, { label: string; values: Record<string, number> }> = {
  default: { label: "LPCVD – poly-Si (default)", values: { temperature_K: 850, pressure_Pa: 1000, precursor_flow_sccm: 100, carrier_flow_sccm: 300, deposition_time_s: 600 } },
  lowT: { label: "Low T / low P", values: { temperature_K: 800, pressure_Pa: 300, precursor_flow_sccm: 80, carrier_flow_sccm: 200, deposition_time_s: 900 } },
  highT: { label: "High T / high flow", values: { temperature_K: 950, pressure_Pa: 1500, precursor_flow_sccm: 200, carrier_flow_sccm: 500, deposition_time_s: 300 } },
};

const SPECS: { key: string; label: (p: any) => string; min: number; max: number; step: number; unit: string }[] = [
  { key: "temperature_K", label: () => "Reactor Temperature", min: 500, max: 1200, step: 1, unit: "K" },
  { key: "pressure_Pa", label: () => "Reactor Pressure", min: 100, max: 5000, step: 10, unit: "Pa" },
  { key: "precursor_flow_sccm", label: (p) => `Precursor Flow Rate (${p.precursor})`, min: 10, max: 500, step: 1, unit: "sccm" },
  { key: "carrier_flow_sccm", label: (p) => `Carrier Gas Flow (${p.carrier})`, min: 10, max: 1000, step: 1, unit: "sccm" },
  { key: "deposition_time_s", label: () => "Deposition Time", min: 10, max: 3600, step: 10, unit: "s" },
];

export function ProcessParams() {
  const process = useStore((s) => s.project!.process);
  const materialsDb = useStore((s) => s.materialsDb);
  const films = materialsDb?.films ?? {};
  const patchLocal = useStore((s) => s.patchProcessLocal);
  const patch = useStore((s) => s.patchConfig);
  const nz = useStore((s) => s.project!.reactor.n_heater_zones);
  const stale = useStore((s) => s.stale);
  const preset = Object.entries(PRESETS).find(([, p]) => Object.entries(p.values).every(([k, v]) => (process as any)[k] === v))?.[0] ?? "custom";
  const offs = process.zone_offsets_K.length === nz ? process.zone_offsets_K : Array(nz).fill(0);
  return (
    <div className="panel" data-testid="process-params">
      <div className="plot-head"><h3>Process Parameters</h3>
        <span style={{ display: "flex", gap: 8, alignItems: "center" }}><span className="note">Presets</span>
          <select data-testid="preset" value={preset} onChange={(e) => { const p = PRESETS[e.target.value]; if (p) patch({ process: p.values }); }}>
            {preset === "custom" && <option value="custom">Custom</option>}
            {Object.entries(PRESETS).map(([k, p]) => <option key={k} value={k}>{p.label}</option>)}
          </select></span></div>
      {SPECS.map((sp) => {
        const v = (process as any)[sp.key] as number;
        return (
          <div className="pp-row" key={sp.key}>
            <label>{sp.label(process)}</label>
            <div className="val"><NumField testId={`pp-${sp.key}`} value={v} min={sp.min} max={sp.max} onCommit={(x) => patchLocal({ [sp.key]: x })} /><span>{sp.unit}</span></div>
            <div className="sl"><span>{sp.min}</span>
              <input type="range" data-testid={`slider-${sp.key}`} min={sp.min} max={sp.max} step={sp.step} value={v} onChange={(e) => patchLocal({ [sp.key]: +e.target.value })} /><span>{sp.max}</span></div>
          </div>
        );
      })}
      <details>
        <summary className="note" style={{ cursor: "pointer" }}>Film chemistry, heater zones & kinetics</summary>
      <div className="row"><span>Film chemistry</span>
        <select data-testid="film-select" value={process.film_id} onChange={(e) => patch({ process: { film_id: e.target.value } })}>
          {Object.entries<any>(films).map(([k, f]) => <option key={k} value={k}>{f.name}</option>)}
        </select></div>

        {offs.map((o: number, i: number) => (
          <div className="row" key={i}><span>Zone {i + 1} offset [K]</span>
            <NumField testId={`zone-${i}`} width={80} min={-150} max={150} value={o} onCommit={(v) => { const n = [...offs]; n[i] = v ?? 0; patch({ process: { zone_offsets_K: n } }); }} /></div>
        ))}
        <div className="row"><span>A override [m/s]</span><NumField nullable width={110} min={0} value={process.kinetics_A_m_s} onCommit={(v) => patch({ process: { kinetics_A_m_s: v } })} /></div>
        <div className="row"><span>Ea override [J/mol]</span><NumField nullable width={110} min={0} max={1e6} value={process.kinetics_Ea_J_mol} onCommit={(v) => patch({ process: { kinetics_Ea_J_mol: v } })} /></div>
        <div className="note">Blank = film-library default (calibration-grade, see Materials).</div>
      </details>
      {stale && <div className="stale" data-testid="stale-badge">Inputs changed since the displayed results — run again to update.</div>}
    </div>
  );
}
