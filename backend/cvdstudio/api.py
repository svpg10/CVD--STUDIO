"""FastAPI application. Thin layer over the independent modules (projects, geometry, meshing, jobs, results, reports)."""
from __future__ import annotations

import json
import os
import tempfile
import time
import uuid
from pathlib import Path
from typing import Any, Optional

import numpy as np
from fastapi import FastAPI, File, HTTPException, Query, UploadFile
from fastapi.responses import Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import cadimport, gasprops, importers, library, materials, meshing, reports
from .geometry import build_assembly, solver_domain
from .jobs import JobManager
from .projects import ProjectStore, rebuild_assembly
from .results import RunResult, clean, list_fields
from .schemas import (MeshSettings, PhysicsConfig, ProcessParams, Project, ReactorSpec, RunRecord, SolverSettings)
from .solver import SimConfig


class ComponentState(BaseModel):
    id: str
    visible: Optional[bool] = None
    selected: Optional[bool] = None


class ComponentStateBatch(BaseModel):
    updates: list[ComponentState]
    exclusive_selection: bool = False


class AddComponent(BaseModel):
    template: str
    parent_id: str = "reactor"
    params: dict[str, Any] = {}


class RunRequest(BaseModel):
    label: str = ""
    process: dict[str, Any] = {}
    solver: dict[str, Any] = {}


class SaveAs(BaseModel):
    filename: str


class ConfigPatch(BaseModel):
    process: Optional[dict[str, Any]] = None
    physics: Optional[dict[str, Any]] = None
    mesh: Optional[dict[str, Any]] = None
    solver: Optional[dict[str, Any]] = None
    ui: Optional[dict[str, Any]] = None
    name: Optional[str] = None


def create_app(data_dir: str | Path | None = None) -> FastAPI:
    data = Path(data_dir or os.environ.get("CVD_DATA_DIR") or Path(__file__).resolve().parent.parent / "data")
    store = ProjectStore(data)
    app = FastAPI(title="CVD Studio API", version="1.0.0")
    app.state.store = store
    app.state.job_managers = {}

    def jm(pid: str) -> JobManager:
        if pid not in app.state.job_managers:
            app.state.job_managers[pid] = JobManager(store.dir(pid) / "runs")
        return app.state.job_managers[pid]

    def get_project(pid: str) -> Project:
        try:
            return store.load(pid)
        except KeyError:
            raise HTTPException(404, f"project {pid} not found")

    def run_result(pid: str, rid: str) -> RunResult:
        d = store.dir(pid) / "runs" / rid
        if not (d / "results.json").exists():
            raise HTTPException(404, f"run {rid} has no results (status: {_status(pid, rid).get('state')})")
        return RunResult(d)

    def _status(pid: str, rid: str) -> dict:
        try:
            return jm(pid).status(rid)
        except KeyError:
            raise HTTPException(404, f"run {rid} not found")

    def sync_runs(pid: str) -> Project:
        proj = get_project(pid)
        changed = False
        for r in proj.runs:
            try:
                st = jm(pid).status(r.id)
            except KeyError:
                continue
            if st["state"] != r.status or (st["state"] == "completed" and not r.summary):
                r.status = st["state"]
                r.summary = st.get("summary", r.summary) or r.summary
                changed = True
        if changed:
            store.save(proj)
        return proj

    def sim_config(proj: Project, req: RunRequest | None = None) -> SimConfig:
        proc = proj.process.model_dump()
        proc.update(req.process if req else {})
        sol = proj.solver.model_dump()
        sol.update(req.solver if req else {})
        return SimConfig(proj.reactor, ProcessParams(**proc), proj.physics, proj.mesh, SolverSettings(**sol))

    # ---------------------------------------------------------------- system / library / database
    @app.get("/api/health")
    def health():
        return {"status": "ok", "time": time.time()}

    @app.get("/api/library")
    def lib():
        return {"reactors": library.list_reactors(), "component_templates": [
            {"id": k, "title": v["title"], "defaults": v["defaults"]} for k, v in library.COMPONENT_TEMPLATES.items()]}

    @app.get("/api/materials")
    def mats():
        return materials.list_database()

    @app.get("/api/physics")
    def physics_docs():
        return {"equations": [{"module": k, "equation": v} for k, v in reports.EQUATIONS], "assumptions": reports.ASSUMPTIONS,
                "solution_class": "Reduced-order axisymmetric (not full 3D CFD)", "fields": list_fields()}

    @app.get("/api/gas-properties")
    def gas_props(T: float = Query(850.0, gt=100, lt=3000), P: float = Query(1000.0, gt=0.1), x_precursor: float = Query(0.25, ge=0, lt=1)):
        x = {"SiH4": x_precursor, "N2": 1 - x_precursor}
        m = gasprops.mixture(T, x)
        return {"T_K": T, "P_Pa": P, "mixture": {k: float(v) for k, v in m.items()},
                "D_SiH4_mix_m2_s": float(gasprops.diffusion_in_mixture("SiH4", T, P, x)),
                "mean_free_path_m": float(gasprops.mean_free_path(T, P)),
                "pure": {s: {"mu_Pa_s": float(gasprops.viscosity_pure(s, T)), "k_W_mK": float(gasprops.conductivity_pure(s, T)),
                             "cp_J_molK": float(gasprops.cp_molar(s, T))} for s in ("N2", "SiH4", "H2")}}

    # ---------------------------------------------------------------- projects
    @app.get("/api/projects")
    def list_projects():
        return {"projects": store.list(), "files": sorted(p.name for p in (data / "files").glob("*.cvdproj"))}

    @app.post("/api/projects")
    def new_project(body: dict):
        try:
            proj = store.create(body.get("library_id", "vertical_lpcvd_6"), body.get("name"))
        except KeyError:
            raise HTTPException(404, "unknown library id")
        return _project_payload(proj)

    def _project_payload(proj: Project) -> dict:
        d = proj.model_dump(mode="json")
        d["diagnostics"] = store.diagnose(proj)
        return d

    @app.get("/api/projects/{pid}")
    def get_proj(pid: str):
        return _project_payload(sync_runs(pid))

    @app.delete("/api/projects/{pid}")
    def del_proj(pid: str):
        get_project(pid)
        store.delete(pid)
        app.state.job_managers.pop(pid, None)
        return {"deleted": pid}

    @app.patch("/api/projects/{pid}/config")
    def patch_config(pid: str, patch: ConfigPatch):
        proj = get_project(pid)
        try:
            if patch.process is not None:
                proj.process = ProcessParams(**{**proj.process.model_dump(), **patch.process})
            if patch.physics is not None:
                proj.physics = PhysicsConfig(**{**proj.physics.model_dump(), **patch.physics})
            if patch.mesh is not None:
                proj.mesh = MeshSettings(**{**proj.mesh.model_dump(), **patch.mesh})
            if patch.solver is not None:
                proj.solver = SolverSettings(**{**proj.solver.model_dump(), **patch.solver})
        except Exception as e:  # pydantic ValidationError
            raise HTTPException(422, str(e))
        if patch.ui is not None:
            proj.ui.update(patch.ui)
        if patch.name:
            proj.name = patch.name
        store.save(proj)
        return _project_payload(proj)

    @app.put("/api/projects/{pid}/reactor")
    def put_reactor(pid: str, spec: dict):
        proj = get_project(pid)
        try:
            new_spec = ReactorSpec(**{**proj.reactor.model_dump(), **spec})
        except Exception as e:
            raise HTTPException(422, str(e))
        proj.reactor = new_spec
        proj.assembly = rebuild_assembly(proj, new_spec)
        store.save(proj)
        out = _project_payload(proj)
        out["solver_domain"] = solver_domain(new_spec).__dict__
        return out

    # ---------------------------------------------------------------- components
    @app.post("/api/projects/{pid}/components/state")
    def comp_state(pid: str, batch: ComponentStateBatch):
        proj = get_project(pid)
        by = proj.assembly.by_id()
        if batch.exclusive_selection:
            for c in proj.assembly.components:
                c.selected = False
        for u in batch.updates:
            if u.id not in by:
                raise HTTPException(404, f"component {u.id} not found")
            if u.visible is not None:
                by[u.id].visible = u.visible
            if u.selected is not None:
                by[u.id].selected = u.selected
        store.save(proj)
        return {"ok": True, "selected": [c.id for c in proj.assembly.components if c.selected]}

    @app.post("/api/projects/{pid}/components")
    def add_component(pid: str, body: AddComponent):
        proj = get_project(pid)
        by = proj.assembly.by_id()
        if body.parent_id not in by:
            raise HTTPException(404, f"parent {body.parent_id} not found")
        cid = f"{body.template}_{uuid.uuid4().hex[:5]}"
        try:
            comp = library.instantiate_component(body.template, body.params, cid, body.parent_id)
        except KeyError:
            raise HTTPException(404, "unknown template")
        proj.assembly.components.append(comp)
        store.save(proj)
        return comp.model_dump(mode="json")

    @app.delete("/api/projects/{pid}/components/{cid}")
    def del_component(pid: str, cid: str):
        proj = get_project(pid)
        by = proj.assembly.by_id()
        if cid not in by:
            raise HTTPException(404, "component not found")
        if not by[cid].props.get("user_added"):
            raise HTTPException(409, "parametric components are removed by editing the reactor parameters, not deleted")
        kill = {cid}
        grew = True
        while grew:
            grew = False
            for c in proj.assembly.components:
                if c.parent_id in kill and c.id not in kill:
                    kill.add(c.id)
                    grew = True
        proj.assembly.components = [c for c in proj.assembly.components if c.id not in kill]
        store.save(proj)
        return {"deleted": sorted(kill)}

    @app.get("/api/projects/{pid}/assets/{key:path}")
    def asset(pid: str, key: str):
        get_project(pid)
        try:
            return store.load_asset(pid, key)
        except FileNotFoundError:
            raise HTTPException(404, f"missing asset {key}")

    # ---------------------------------------------------------------- mesh
    @app.post("/api/projects/{pid}/mesh")
    def make_mesh(pid: str):
        proj = get_project(pid)
        dom = solver_domain(proj.reactor)
        d = store.dir(pid) / "mesh"
        d.mkdir(exist_ok=True)
        t0 = time.time()
        try:
            m = meshing.stack_mesh(dom, proj.mesh, str(d / "stack2d.msh"))
        except Exception as e:  # noqa: BLE001
            raise HTTPException(500, f"meshing failed: {e}")
        stats = meshing.mesh_stats(m)
        stats["wall_time_s"] = time.time() - t0
        q = meshing.triangle_quality(m)
        np.savez_compressed(d / "stack2d.npz", nodes=m.nodes, tris=m.tris, quality=q)
        out: dict[str, Any] = {"stats": stats, "mesh2d": {"nodes": m.nodes.tolist(), "tris": m.tris.tolist(), "quality": q.tolist()},
                               "domain": {"r": [0, dom.wafer_radius], "z": [dom.stack_z_lo, dom.stack_z_hi]}}
        if proj.mesh.generate_3d_inspection:
            m3 = meshing.generate_annulus_3d(dom.wafer_radius, dom.tube_radius, dom.stack_z_hi - dom.stack_z_lo,
                                             max(proj.mesh.base_size_m * 3, 0.02))
            out["mesh3d_stats"] = m3["stats"]
        return out

    @app.get("/api/projects/{pid}/mesh")
    def get_mesh(pid: str):
        get_project(pid)
        f = store.dir(pid) / "mesh" / "stack2d.npz"
        if not f.exists():
            raise HTTPException(404, "no mesh generated yet")
        z = np.load(f)
        m = meshing.Mesh2D(z["nodes"], z["tris"])
        return {"stats": meshing.mesh_stats(m), "mesh2d": {"nodes": z["nodes"].tolist(), "tris": z["tris"].tolist(), "quality": z["quality"].tolist()}}

    # ---------------------------------------------------------------- import / export / project files
    @app.post("/api/projects/{pid}/import")
    async def import_file(pid: str, file: UploadFile = File(...), unit_scale: float = Query(1e-3, gt=0)):
        proj = get_project(pid)
        name = Path(file.filename or "upload").name
        ext = Path(name).suffix.lower()
        raw = await file.read()
        if not raw:
            raise HTTPException(400, "empty file")
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / name
            path.write_bytes(raw)
            try:
                if ext in cadimport.STEP_EXT | cadimport.IGES_EXT | {".stl"}:
                    res = cadimport.import_cad(str(path), unit_scale=unit_scale)
                    root_id = f"import_{uuid.uuid4().hex[:6]}"
                    comps = cadimport.parts_to_components(res, root_id, "reactor", lambda k, v, f: store.store_asset(pid, k, v, f))
                    proj.assembly.components.extend(comps)
                    rec = {"id": root_id, "kind": "cad", "format": res.fmt, "source": name, "diagnostics": res.diagnostics,
                           "n_components": len(comps)}
                elif ext == ".msh":
                    m = importers.import_msh(str(path))
                    key = f"assets/mesh_{uuid.uuid4().hex[:6]}.npz"
                    store.store_asset(pid, key, m["points"].astype(np.float32), m["surface_faces"].astype(np.int32))
                    rec = {"id": key, "kind": "gmsh_mesh", "source": name, "asset": key, **{k: m[k] for k in ("n_points", "cell_counts", "dimension", "bbox_min", "bbox_max", "diagnostics")}}
                elif ext in (".vtk", ".vtu"):
                    v = importers.import_vtk(str(path))
                    key = f"assets/result_{uuid.uuid4().hex[:6]}.npz"
                    store.store_asset(pid, key, v["points"].astype(np.float32), v["faces"].astype(np.int32))
                    fld_path = store.dir(pid) / key.replace(".npz", "_fields.npz")
                    np.savez_compressed(fld_path, **{k: np.asarray(f["values"]) for k, f in v["fields"].items()})
                    rec = {"id": key, "kind": "vtk_result", "source": name, "asset": key, "fields_asset": fld_path.name,
                           "n_points": v["n_points"], "cell_counts": v["cell_counts"], "diagnostics": v["diagnostics"],
                           "fields": {k: {kk: vv for kk, vv in f.items() if kk != "values"} for k, f in v["fields"].items()}}
                elif ext in (".json", ".yaml", ".yml"):
                    cfgd = importers.import_config(raw.decode("utf-8", "replace"), name)
                    ign = cfgd.pop("_ignored", [])
                    if "reactor" in cfgd:
                        spec = ReactorSpec(**{**proj.reactor.model_dump(), **cfgd["reactor"]})
                        proj.reactor, proj.assembly = spec, rebuild_assembly(proj, spec)
                    if "process" in cfgd:
                        proj.process = ProcessParams(**{**proj.process.model_dump(), **cfgd["process"]})
                    if "physics" in cfgd:
                        proj.physics = PhysicsConfig(**{**proj.physics.model_dump(), **cfgd["physics"]})
                    if "mesh" in cfgd:
                        proj.mesh = MeshSettings(**{**proj.mesh.model_dump(), **cfgd["mesh"]})
                    if "solver" in cfgd:
                        proj.solver = SolverSettings(**{**proj.solver.model_dump(), **cfgd["solver"]})
                    rec = {"id": f"cfg_{uuid.uuid4().hex[:6]}", "kind": "config", "source": name, "applied": list(cfgd), "ignored_keys": ign, "diagnostics": []}
                elif ext == ".cvdproj":
                    raise HTTPException(400, "use POST /api/projects/open to open a .cvdproj")
                else:
                    raise HTTPException(415, f"unsupported file type '{ext}'")
            except HTTPException:
                raise
            except ValueError as e:
                raise HTTPException(422, str(e))
            except Exception as e:  # noqa: BLE001
                raise HTTPException(422, f"import failed: {type(e).__name__}: {e}")
        proj.imports.append(rec)
        store.save(proj)
        return {"import": rec, "project": _project_payload(proj)}

    @app.get("/api/projects/{pid}/imports/{iid:path}/surface")
    def import_surface(pid: str, iid: str, field: Optional[str] = None):
        proj = get_project(pid)
        rec = next((r for r in proj.imports if r["id"] == iid), None)
        if not rec or "asset" not in rec:
            raise HTTPException(404, "import not found")
        out = {"record": {k: v for k, v in rec.items()}, **store.load_asset(pid, rec["asset"])}
        if field and rec.get("fields_asset"):
            z = np.load(store.dir(pid) / "assets" / rec["fields_asset"])
            if field not in z.files:
                raise HTTPException(404, f"field {field} not in file")
            vals = z[field]
            out["field"] = {"name": field, "values": vals.tolist(), "min": float(np.nanmin(vals)), "max": float(np.nanmax(vals))}
        return out

    @app.post("/api/projects/{pid}/save-as")
    def save_as(pid: str, body: SaveAs):
        get_project(pid)
        p = store.save_as(pid, body.filename)
        return {"path": str(p), "name": p.name, "size": p.stat().st_size}

    @app.get("/api/projects/{pid}/export")
    def export(pid: str):
        proj = get_project(pid)
        return Response(store.export(pid), media_type="application/zip",
                        headers={"Content-Disposition": f'attachment; filename="{proj.name.replace(" ", "_")}.cvdproj"'})

    @app.post("/api/projects/open")
    async def open_project(file: UploadFile = File(...)):
        try:
            proj, diags = store.open_bytes(await file.read())
        except ValueError as e:
            raise HTTPException(422, str(e))
        return {"project": _project_payload(proj), "diagnostics": diags}

    @app.post("/api/projects/open-file")
    def open_saved(body: SaveAs):
        p = data / "files" / Path(body.filename).name
        if not p.exists():
            raise HTTPException(404, "no such saved project")
        try:
            proj, diags = store.open_bytes(p.read_bytes())
        except ValueError as e:
            raise HTTPException(422, str(e))
        return {"project": _project_payload(proj), "diagnostics": diags}

    # ---------------------------------------------------------------- runs
    @app.post("/api/projects/{pid}/runs")
    def start_run(pid: str, req: RunRequest = RunRequest()):
        proj = get_project(pid)
        errs = [d for d in proj.reactor.diagnostics() if d.startswith("ERROR")]
        if errs:
            raise HTTPException(422, "; ".join(errs))
        try:
            cfg = sim_config(proj, req)
        except Exception as e:
            raise HTTPException(422, str(e))
        rid = jm(pid).submit(cfg, req.label)
        proj.runs.append(RunRecord(id=rid, created=time.strftime("%Y-%m-%dT%H:%M:%S"), status="running", label=req.label, config_hash=cfg.hash()))
        store.save(proj)
        return {"run_id": rid, "status": _status(pid, rid)}

    @app.get("/api/projects/{pid}/runs")
    def runs(pid: str):
        proj = sync_runs(pid)
        return {"runs": [{**r.model_dump(mode="json"), "live": _status(pid, r.id)} for r in proj.runs]}

    @app.get("/api/projects/{pid}/runs/{rid}")
    def run_status(pid: str, rid: str, tail: int = 20):
        get_project(pid)
        return {"status": _status(pid, rid), "log": jm(pid).progress_log(rid, tail)}

    @app.post("/api/projects/{pid}/runs/{rid}/{action}")
    def run_action(pid: str, rid: str, action: str):
        get_project(pid)
        _status(pid, rid)
        try:
            {"cancel": jm(pid).cancel, "pause": jm(pid).pause, "resume": jm(pid).resume_paused, "restart": jm(pid).restart}[action](rid)
        except KeyError:
            raise HTTPException(404, f"unknown action {action}")
        except RuntimeError as e:
            raise HTTPException(409, str(e))
        return {"status": _status(pid, rid)}

    @app.delete("/api/projects/{pid}/runs/{rid}")
    def delete_run(pid: str, rid: str):
        import shutil
        proj = get_project(pid)
        st = _status(pid, rid)
        if st["state"] in ("running", "paused"):
            raise HTTPException(409, "cancel the run first")
        shutil.rmtree(store.dir(pid) / "runs" / rid, ignore_errors=True)
        proj.runs = [r for r in proj.runs if r.id != rid]
        store.save(proj)
        return {"deleted": rid}

    # ---------------------------------------------------------------- results
    @app.get("/api/projects/{pid}/runs/{rid}/summary")
    def run_summary(pid: str, rid: str):
        res = run_result(pid, rid)
        return clean({"summary": res.meta["summary"], "per_wafer": res.meta["per_wafer"], "diagnostics": res.meta["diagnostics"],
                      "meta": res.meta["meta"], "fields": list_fields()})

    @app.get("/api/projects/{pid}/runs/{rid}/fields/{name}")
    def run_field(pid: str, rid: str, name: str, t: Optional[int] = None):
        res = run_result(pid, rid)
        try:
            return res.field(name, t)
        except KeyError:
            raise HTTPException(404, f"unknown field {name}")

    @app.get("/api/projects/{pid}/runs/{rid}/plots")
    def run_plots(pid: str, rid: str, wafers: Optional[str] = None, face: str = "front"):
        res = run_result(pid, rid)
        ws = [int(x) for x in wafers.split(",") if x.strip()] if wafers else None
        return res.plots(ws, face)

    @app.get("/api/projects/{pid}/runs/{rid}/probe")
    def run_probe(pid: str, rid: str, r_mm: float = 0.0, z_mm: float = 0.0, t: Optional[int] = None):
        return run_result(pid, rid).probe(r_mm * 1e-3, z_mm * 1e-3, t)

    @app.get("/api/projects/{pid}/runs/{rid}/report")
    def run_report(pid: str, rid: str, fmt: str = "html"):
        proj = get_project(pid)
        res = run_result(pid, rid)
        if fmt not in ("html", "pdf", "md", "json"):
            raise HTTPException(400, "fmt must be html|pdf|md|json")
        body, mime, ext = reports.build_report(res, proj.name, fmt)
        return Response(body, media_type=mime, headers={"Content-Disposition": f'inline; filename="cvd_report_{rid}.{ext}"'})

    # The built frontend (npm run build copies it here). Mounted last so every /api route wins;
    # html=True serves index.html at / and 404.html with status 404 for unknown paths.
    ui = Path(__file__).resolve().parent / "static"
    if ui.is_dir():
        app.mount("/", StaticFiles(directory=ui, html=True), name="ui")

    return app


app = create_app()
