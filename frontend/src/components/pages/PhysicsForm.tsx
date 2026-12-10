"use client";
import { useStore } from "@/lib/store";
import { NumField } from "../ui/NumField";

const FIELDS: { k: string; label: string; min: number; max: number; unit?: string }[] = [
  { k: "wafer_emissivity", label: "Wafer emissivity", min: 0.01, max: 1 },
  { k: "wall_emissivity", label: "Wall emissivity", min: 0.01, max: 1 },
  { k: "stack_edge_view_factor", label: "Stack-edge view factor to wall", min: 0, max: 1 },
  { k: "flange_temperature_K", label: "Flange temperature", min: 250, max: 1000, unit: "K" },
  { k: "zone_blend_m", label: "Heater-zone blend length", min: 1e-4, max: 0.5, unit: "m" },
  { k: "end_decay_m", label: "End-cap decay length", min: 1e-3, max: 1, unit: "m" },
];

export function PhysicsForm({ compact }: { compact?: boolean }) {
  const physics = useStore((s) => s.project!.physics);
  const patch = useStore((s) => s.patchConfig);
  return (
    <div data-testid="physics-form">
      <div className={compact ? "" : "form-grid"}>
        {FIELDS.map((f) => (
          <label key={f.k} className={compact ? "row" : ""} style={compact ? { margin: "6px 0" } : undefined}>
            <span>{f.label}{f.unit ? ` [${f.unit}]` : ""}</span>
            <NumField testId={`phys-${f.k}`} width={compact ? 80 : "100%"} min={f.min} max={f.max} value={(physics as any)[f.k]} onCommit={(v) => patch({ physics: { [f.k]: v } })} />
          </label>
        ))}
      </div>
      <label className="chk"><input type="checkbox" data-testid="phys-wall-dep" checked={physics.include_wall_deposition} onChange={(e) => patch({ physics: { include_wall_deposition: e.target.checked } })} />Deposition on hot tube wall (precursor sink)</label>
      <label className="chk"><input type="checkbox" data-testid="phys-expansion" checked={physics.include_gas_expansion} onChange={(e) => patch({ physics: { include_gas_expansion: e.target.checked } })} />Gas expansion (SiH₄ → Si + 2 H₂)</label>
    </div>
  );
}
