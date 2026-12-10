"use client";
import { useStore, currentField } from "@/lib/store";
import { cssGradient, formatValue, niceTicks } from "@/lib/colormap";
import { effectiveRange } from "@/lib/fieldSampling";
import type { FieldName } from "@/lib/types";
import { Icon } from "@/components/ui/Icon";

export const FIELD_OPTIONS: [FieldName, string][] = [
  ["film_thickness", "Film Thickness"], ["temperature", "Temperature"], ["pressure", "Pressure"], ["velocity", "Gas Velocity"],
  ["concentration", "Precursor Concentration"], ["deposition_rate", "Deposition Rate"], ["mesh_quality", "Mesh Quality"],
];

export function DisplayOptions() {
  const s = useStore();
  const field = useStore(currentField);
  const r = effectiveRange(field, s.rangeMode, s.rangeMin, s.rangeMax);
  return (
    <div className="panel display" data-testid="display-options">
      <h3>Display Options</h3>
      <div className="row"><span>View Mode</span>
        <span className="seg">
          <button className={s.viewMode === "3d" ? "on" : ""} onClick={() => s.set({ viewMode: "3d" })}>3D View</button>
          <button className={s.viewMode === "2d" ? "on" : ""} onClick={() => s.set({ viewMode: "2d" })}>2D Slice</button>
        </span></div>
      <div className="row"><span>Color Field</span>
        <select data-testid="color-field" value={s.colorField} onChange={(e) => s.setField(e.target.value as FieldName)}>
          {FIELD_OPTIONS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
        </select></div>
      <div style={{ display: "flex", gap: 10, height: 120, margin: "4px 0 6px" }}>
        <div style={{ width: 18, borderRadius: 3, background: cssGradient("to top"), border: "1px solid #fff3" }} />
        <div style={{ display: "flex", flexDirection: "column", justifyContent: "space-between", fontSize: 11.5 }}>
          {niceTicks(r, 5).reverse().map((t, i) => <span key={i}>{field ? `${formatValue(t, 4)} ${field.unit}` : "—"}</span>)}
        </div>
      </div>
      <div className="row" style={{ margin: "2px 0" }}>
        <span className="note">Range</span>
        <span className="seg">
          <button className={s.rangeMode === "auto" ? "on" : ""} onClick={() => s.set({ rangeMode: "auto" })}>Auto</button>
          <button className={s.rangeMode === "manual" ? "on" : ""} data-testid="range-manual" onClick={() => s.set({ rangeMode: "manual", rangeMin: r.min, rangeMax: r.max })}>Manual</button>
        </span>
      </div>
      {s.rangeMode === "manual" && (
        <div className="row" style={{ margin: "2px 0" }}>
          <input type="number" style={{ width: 90 }} value={s.rangeMin} onChange={(e) => s.set({ rangeMin: +e.target.value })} />
          <input type="number" style={{ width: 90 }} value={s.rangeMax} onChange={(e) => s.set({ rangeMax: +e.target.value })} />
        </div>
      )}
      <label className="chk"><input type="checkbox" checked={s.showReactor} onChange={(e) => s.set({ showReactor: e.target.checked })} />Show reactor</label>
      <label className="chk"><input type="checkbox" checked={s.showWafers} onChange={(e) => s.set({ showWafers: e.target.checked })} />Show wafers</label>
      <label className="chk"><input type="checkbox" data-testid="show-streamlines" checked={s.showStreamlines} onChange={(e) => s.set({ showStreamlines: e.target.checked })} />Show streamlines</label>
      <label className="chk"><input type="checkbox" data-testid="show-mesh" checked={s.showMesh} onChange={(e) => { s.set({ showMesh: e.target.checked }); if (e.target.checked) s.ensureField("mesh_quality"); }} />Show mesh</label>
      <div className="row"><span>Slice plane</span>
        <select value={s.slicePlane} onChange={(e) => s.set({ slicePlane: e.target.value as any })}>
          <option value="none">None</option><option value="xz">Half X–Z</option><option value="yz">Half Y–Z</option><option value="axial">Axial cut</option>
        </select></div>
      <button className="btn" style={{ width: "100%", justifyContent: "center" }} onClick={() => { s.camera("reset"); s.set({ exploded: 0, slicePlane: "xz", opacity: 1 }); }}><Icon name="restart" />Reset view</button>
    </div>
  );
}
