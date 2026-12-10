"use client";
import { useRef, useState } from "react";
import { useStore, type TopTab } from "@/lib/store";
import { api } from "@/lib/api";
import { Icon } from "@/components/ui/Icon";

export const DEFAULT_PROCESS = {
  temperature_K: 850, pressure_Pa: 1000, precursor_flow_sccm: 100, carrier_flow_sccm: 300, deposition_time_s: 600,
  zone_offsets_K: [0, 0, 0], kinetics_A_m_s: null, kinetics_Ea_J_mol: null,
};
const TABS: [TopTab, string][] = [["simulation", "Simulation"], ["geometry", "Geometry"], ["physics", "Physics"], ["results", "Results"], ["graphs", "Graphs"], ["report", "Report"]];

export function TopNav() {
  const { tab, setTab, startRun, runStatus, project, patchConfig, library } = useStore();
  const [open, setOpen] = useState(false);
  const busy = runStatus && ["running", "queued", "paused"].includes(runStatus.state);
  const reset = async () => {
    const n = project?.reactor.n_heater_zones ?? 3;
    await patchConfig({ process: { ...DEFAULT_PROCESS, zone_offsets_K: Array(n).fill(0) } });
    useStore.getState().camera("reset");
  };
  return (
    <div className="topnav">
      <span className="brand">CVD Studio</span>
      <span className="tagline">Chemical Vapor Deposition · Thin-Film Uniformity Modeling</span>
      <div className="tabs" role="tablist">
        {TABS.map(([k, label]) => (
          <button key={k} role="tab" data-testid={`tab-${k}`} className={`tab${tab === k ? " active" : ""}`} onClick={() => setTab(k)}>{label}</button>
        ))}
      </div>
      <span className="spacer" />
      <button className="btn primary" data-testid="run-top" disabled={!!busy} onClick={() => startRun()}><Icon name="play" />Run simulation</button>
      <button className="btn" data-testid="reset-top" onClick={reset}><Icon name="restart" />Reset</button>
      <button className="btn" data-testid="settings" title="Project & settings" aria-label="Project and settings" onClick={() => setOpen(true)}><Icon name="settings" /></button>
      {open && <ProjectDialog onClose={() => setOpen(false)} libraryReactors={library?.reactors ?? []} />}
    </div>
  );
}

function ProjectDialog({ onClose, libraryReactors }: { onClose: () => void; libraryReactors: any[] }) {
  const { project, loadProject, newProject, set } = useStore();
  const [name, setName] = useState(project?.name ?? "project");
  const [saved, setSaved] = useState<{ projects: any[]; files: string[] } | null>(null);
  const [msg, setMsg] = useState("");
  const file = useRef<HTMLInputElement>(null);
  const refresh = () => api.listProjects().then(setSaved).catch((e) => setMsg(String(e)));
  useState(() => { refresh(); return 0; });
  const run = async (fn: () => Promise<any>, ok: string) => { try { await fn(); setMsg(ok); refresh(); } catch (e) { setMsg(`Error: ${e instanceof Error ? e.message : e}`); } };
  return (
    <div className="dialog-back" onClick={onClose}>
      <div className="dialog" onClick={(e) => e.stopPropagation()} data-testid="project-dialog">
        <h3>Project</h3>
        <div className="row"><span>New from library</span>
          <select data-testid="new-library" defaultValue="" onChange={(e) => { if (e.target.value) run(() => newProject(e.target.value), "Created new project"); e.target.value = ""; }}>
            <option value="">Select reactor…</option>
            {libraryReactors.map((r) => <option key={r.id} value={r.id}>{r.title}</option>)}
          </select>
        </div>
        <div className="row"><span>Save as (.cvdproj)</span>
          <span><input type="text" value={name} onChange={(e) => setName(e.target.value)} />{" "}
            <button className="btn small" data-testid="save-as" onClick={() => run(() => api.saveAs(project!.id, name), "Saved")}>Save</button></span></div>
        <div className="row"><span>Download .cvdproj</span><a className="btn small" data-testid="export" href={api.exportUrl(project!.id)} download>Export</a></div>
        <div className="row"><span>Open .cvdproj file</span>
          <span><input ref={file} type="file" accept=".cvdproj,.zip" hidden onChange={(e) => { const f = e.target.files?.[0]; if (f) run(async () => { const r = await api.openUpload(f); await loadProject(r.project.id); set({ notice: r.diagnostics.length ? `Opened with notes: ${r.diagnostics.join("; ")}` : "Project opened" }); }, "Opened"); }} />
            <button className="btn small" onClick={() => file.current?.click()}>Browse…</button></span></div>
        <h4 style={{ marginTop: 14 }}>Saved files</h4>
        {saved?.files.length ? saved.files.map((f) => (
          <div className="row" key={f}><span>{f}</span>
            <button className="btn small" onClick={() => run(async () => { const r = await api.openSaved(f); await loadProject(r.project.id); }, `Opened ${f}`)}>Open</button></div>
        )) : <div className="note">No saved files yet.</div>}
        <h4 style={{ marginTop: 14 }}>Open projects</h4>
        {saved?.projects.filter((p) => !p.error).map((p) => (
          <div className="row" key={p.id}><span>{p.name}{p.id === project?.id ? " (current)" : ""}</span>
            <span>
              <button className="btn small" onClick={() => run(() => loadProject(p.id), "Loaded")}>Load</button>{" "}
              {p.id !== project?.id && <button className="btn small" onClick={() => run(() => api.deleteProject(p.id), "Deleted")}>Delete</button>}
            </span></div>
        ))}
        {msg && <div className="note" data-testid="project-msg" style={{ marginTop: 8 }}>{msg}</div>}
        <div style={{ textAlign: "right", marginTop: 12 }}><button className="btn" onClick={onClose}>Close</button></div>
      </div>
    </div>
  );
}
