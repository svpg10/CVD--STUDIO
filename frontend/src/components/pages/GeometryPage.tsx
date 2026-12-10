"use client";
import { useRef, useState } from "react";
import { useStore } from "@/lib/store";
import { api } from "@/lib/api";
import { NumField } from "../ui/NumField";

const SPEC: { k: string; label: string; scale: number; unit: string; min: number; max?: number; int?: boolean }[] = [
  { k: "wafer_diameter_m", label: "Wafer diameter", scale: 1e3, unit: "mm", min: 20, max: 450 },
  { k: "wafer_thickness_m", label: "Wafer thickness", scale: 1e6, unit: "µm", min: 100, max: 2000 },
  { k: "n_wafers", label: "Number of wafers", scale: 1, unit: "", min: 1, max: 100, int: true },
  { k: "pitch_m", label: "Wafer pitch", scale: 1e3, unit: "mm", min: 2, max: 60 },
  { k: "tube_inner_radius_m", label: "Tube inner radius", scale: 1e3, unit: "mm", min: 30, max: 600 },
  { k: "tube_wall_m", label: "Tube wall", scale: 1e3, unit: "mm", min: 1, max: 20 },
  { k: "tube_length_m", label: "Tube length", scale: 1e3, unit: "mm", min: 100, max: 4000 },
  { k: "n_heater_zones", label: "Heater zones", scale: 1, unit: "", min: 1, max: 7, int: true },
  { k: "heated_length_m", label: "Heated length", scale: 1e3, unit: "mm", min: 50, max: 4000 },
  { k: "heater_thickness_m", label: "Heater thickness", scale: 1e3, unit: "mm", min: 2, max: 50 },
  { k: "insulation_thickness_m", label: "Insulation thickness", scale: 1e3, unit: "mm", min: 5, max: 200 },
  { k: "housing_wall_m", label: "Housing wall", scale: 1e3, unit: "mm", min: 1, max: 30 },
  { k: "inlet_radius_m", label: "Inlet radius", scale: 1e3, unit: "mm", min: 2, max: 100 },
  { k: "outlet_radius_m", label: "Outlet radius", scale: 1e3, unit: "mm", min: 2, max: 100 },
  { k: "flange_thickness_m", label: "Flange thickness", scale: 1e3, unit: "mm", min: 2, max: 60 },
  { k: "flange_overhang_m", label: "Flange overhang", scale: 1e3, unit: "mm", min: 2, max: 100 },
  { k: "n_boat_rods", label: "Boat rods", scale: 1, unit: "", min: 3, max: 8, int: true },
  { k: "boat_rod_radius_m", label: "Boat rod radius", scale: 1e3, unit: "mm", min: 1, max: 20 },
];

export function GeometryPage() {
  const { project, setReactor, library, patchConfig, set } = useStore();
  const [imp, setImp] = useState<string>("");
  const [unit, setUnit] = useState("1e-3");
  const [meshRes, setMeshRes] = useState<any>(null);
  const [tmpl, setTmpl] = useState("baffle_disc");
  const [parent, setParent] = useState("wafer_boat");
  const file = useRef<HTMLInputElement>(null);
  if (!project) return null;
  const r = project.reactor as any;
  const comps = project.assembly.components;
  const doImport = async (f: File) => {
    try {
      const res = await api.importFile(project.id, f, Number(unit));
      set({ project: res.project, notice: `Imported ${f.name}` });
      setImp(JSON.stringify(res.import, null, 1));
    } catch (e) { set({ error: e instanceof Error ? e.message : String(e) }); }
  };
  const addComp = async () => {
    try { await api.addComponent(project.id, tmpl, parent); set({ project: await api.getProject(project.id), notice: "Component added" }); }
    catch (e) { set({ error: e instanceof Error ? e.message : String(e) }); }
  };
  const mesh = async () => {
    try { setMeshRes(await api.makeMesh(project.id)); } catch (e) { set({ error: e instanceof Error ? e.message : String(e) }); }
  };
  return (
    <div className="page" data-testid="page-geometry">
      <div className="panel">
        <h3>Parametric reactor — {project.reactor.name}</h3>
        <div className="row"><span>Orientation</span>
          <select data-testid="orientation" value={r.orientation} onChange={(e) => setReactor({ ...r, orientation: e.target.value })}><option value="vertical">Vertical</option><option value="horizontal">Horizontal</option></select></div>
        <div className="form-grid">
          {SPEC.map((f) => (
            <label key={f.k}><span>{f.label}{f.unit ? ` [${f.unit}]` : ""}</span>
              <NumField testId={`geo-${f.k}`} width="100%" step={f.int ? 1 : "any"} min={f.min} max={f.max} value={Number((r[f.k] * f.scale).toPrecision(6))}
                onCommit={(v) => v !== null && setReactor({ ...r, [f.k]: f.int ? Math.round(v) : v / f.scale })} /></label>
          ))}
        </div>
        <div className="note" style={{ marginTop: 8 }}>Editing regenerates the component hierarchy; invalid combinations are rejected by the backend with an explanatory message.</div>
        {(project.diagnostics?.length ?? 0) > 0 && <div className="stale">{project.diagnostics!.join(" · ")}</div>}
      </div>
      <div className="panel">
        <h3>Mesh (2D axisymmetric r–z, Gmsh)</h3>
        <div className="form-grid">
          <label><span>Base size [mm]</span><NumField width="100%" min={1} max={100} value={project.mesh.base_size_m * 1e3} onCommit={(v) => v && patchConfig({ mesh: { base_size_m: v / 1e3 } })} /></label>
          <label><span>Edge size [mm]</span><NumField width="100%" min={0.5} max={50} value={project.mesh.edge_size_m * 1e3} onCommit={(v) => v && patchConfig({ mesh: { edge_size_m: v / 1e3 } })} /></label>
          <label><span>Algorithm</span><select value={project.mesh.algorithm} onChange={(e) => patchConfig({ mesh: { algorithm: e.target.value } })}><option value="frontal">Frontal-Delaunay</option><option value="delaunay">Delaunay</option></select></label>
          <label className="chk"><input type="checkbox" checked={project.mesh.generate_3d_inspection} onChange={(e) => patchConfig({ mesh: { generate_3d_inspection: e.target.checked } })} />3D inspection mesh (not solved)</label>
        </div>
        <button className="btn" data-testid="gen-mesh" style={{ marginTop: 8 }} onClick={mesh}>Generate mesh</button>
        {meshRes && <table className="kv" style={{ marginTop: 8 }} data-testid="mesh-stats"><tbody>
          <tr><td>Nodes / elements</td><td>{meshRes.stats.n_nodes} / {meshRes.stats.n_elements}</td></tr>
          <tr><td>Quality min / mean</td><td>{meshRes.stats.quality_min.toFixed(3)} / {meshRes.stats.quality_mean.toFixed(3)}</td></tr>
          <tr><td>Min angle</td><td>{meshRes.stats.min_angle_deg.toFixed(1)}°</td></tr>
          <tr><td>Metric</td><td className="note">{meshRes.stats.metric}</td></tr></tbody></table>}
      </div>
      <div className="panel">
        <h3>Import CAD / mesh / config</h3>
        <div className="note">STEP/STP, IGES/IGS (assembly hierarchy kept), STL, Gmsh .msh, VTK/VTU, JSON/YAML reactor config.</div>
        <div className="row"><span>Length unit of file</span>
          <select value={unit} onChange={(e) => setUnit(e.target.value)}><option value="1e-3">mm</option><option value="1">m</option><option value="1e-2">cm</option><option value="0.0254">inch</option></select></div>
        <input ref={file} type="file" hidden data-testid="import-file" accept=".step,.stp,.iges,.igs,.stl,.msh,.vtk,.vtu,.json,.yaml,.yml" onChange={(e) => { const f = e.target.files?.[0]; if (f) doImport(f); e.target.value = ""; }} />
        <button className="btn" onClick={() => file.current?.click()}>Choose file…</button>
        {imp && <pre className="eq" data-testid="import-result" style={{ maxHeight: 200 }}>{imp}</pre>}
        {project.imports.length > 0 && <><h4 style={{ marginTop: 10 }}>Imported</h4>{project.imports.map((i: any, k) => <div className="note" key={k}>{i.kind}: {i.source} {i.n_components ? `(${i.n_components} parts)` : ""} {(i.diagnostics ?? []).join("; ")}</div>)}</>}
      </div>
      <div className="panel">
        <h3>Add component</h3>
        <div className="row"><select value={tmpl} onChange={(e) => setTmpl(e.target.value)}>{library?.component_templates.map((t: any) => <option key={t.id} value={t.id}>{t.title}</option>)}</select>
          <select value={parent} onChange={(e) => setParent(e.target.value)}>{comps.filter((c) => c.kind === "assembly" || c.kind === "imported").map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}</select>
          <button className="btn small" data-testid="add-comp" onClick={addComp}>Add</button></div>
        <div className="note">User-added components are shown in 3D; they are not part of the solver domain (stated in the run metadata).</div>
      </div>
      <div className="panel wide">
        <h3>Component hierarchy ({comps.length})</h3>
        <div style={{ maxHeight: 340, overflow: "auto" }}>
          <table className="kv" data-testid="component-table"><thead><tr><th>Name</th><th>Kind</th><th>Parent</th><th>Material</th><th>Position [mm]</th><th>Visible</th><th /></tr></thead><tbody>
            {comps.map((c) => (
              <tr key={c.id} style={c.selected ? { background: "#1b3157" } : undefined}>
                <td style={{ cursor: "pointer" }} onClick={() => useStore.getState().selectComponent(c.id)}>{c.name}</td><td>{c.kind}</td><td>{c.parent_id ?? "—"}</td><td>{c.material_id}</td>
                <td>{c.transform.position.map((x) => (x * 1e3).toFixed(1)).join(", ")}</td>
                <td><input type="checkbox" checked={c.visible} onChange={() => useStore.getState().toggleVisible(c.id)} /></td>
                <td>{c.props?.user_added && <button className="btn small" onClick={async () => { await api.deleteComponent(project.id, c.id); set({ project: await api.getProject(project.id) }); }}>Delete</button>}</td>
              </tr>))}
          </tbody></table>
        </div>
      </div>
    </div>
  );
}
