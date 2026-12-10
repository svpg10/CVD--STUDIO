"""Solver job lifecycle (isolated process, pause, cancel, checkpoint restart) + REST API integration."""
import io
import json
import time
import zipfile

import numpy as np
import pytest
import trimesh
from fastapi.testclient import TestClient

from cvdstudio import library
from cvdstudio.api import create_app
from cvdstudio.jobs import JobManager
from cvdstudio.schemas import MeshSettings, PhysicsConfig, ProcessParams, SolverSettings
from cvdstudio.solver import SimConfig


def _cfg(steps, **solver):
    return SimConfig(library.reactor_spec("vertical_lpcvd_6"), ProcessParams(), PhysicsConfig(), MeshSettings(),
                     SolverSettings(n_time_steps=steps, checkpoint_every_steps=5, **solver))


def _wait_state(jm, jid, states, timeout=60):
    t0 = time.time()
    while time.time() - t0 < timeout:
        st = jm.status(jid)
        if st["state"] in states:
            return st
        time.sleep(0.05)
    raise TimeoutError(jm.status(jid))


def test_job_runs_in_separate_process_and_reports_real_progress(tmp_path):
    jm = JobManager(tmp_path)
    jid = jm.submit(_cfg(10))
    pid_seen = set()
    fracs = []
    while True:
        st = jm.status(jid)
        if st.get("pid"):
            pid_seen.add(st["pid"])
        fracs.append(st.get("fraction", 0))
        if st["state"] in ("completed", "failed"):
            break
        time.sleep(0.02)
    assert st["state"] == "completed", st
    import os
    assert os.getpid() not in pid_seen and pid_seen          # solver is isolated from the API process
    log = jm.progress_log(jid, 100)
    steps = [e["step"] for e in log if "step" in e]
    assert steps == list(range(1, 11))                        # one event per real solver step
    assert (tmp_path / jid / "results.json").exists() and (tmp_path / jid / "arrays.npz").exists()


def test_cancel_checkpoint_restart_reproduces_uninterrupted_result(tmp_path):
    ref_jm = JobManager(tmp_path / "ref")
    ref = ref_jm.submit(_cfg(60))
    assert ref_jm.wait(ref, 120)["state"] == "completed"
    ref_sum = json.loads((tmp_path / "ref" / ref / "results.json").read_text())["summary"]

    jm = JobManager(tmp_path / "x")
    jid = jm.submit(_cfg(60))
    _wait_state(jm, jid, {"running"})
    t0 = time.time()
    while jm.status(jid).get("fraction", 0) < 0.3 and time.time() - t0 < 60:
        time.sleep(0.02)
    jm.cancel(jid)
    st = _wait_state(jm, jid, {"cancelled", "completed"})
    assert st["state"] == "cancelled" and st["has_checkpoint"]
    assert st["fraction"] < 1.0
    jm.restart(jid)
    st = jm.wait(jid, 120)
    assert st["state"] == "completed"
    got = json.loads((tmp_path / "x" / jid / "results.json").read_text())["summary"]
    for k in ("mean_thickness_nm", "uniformity_cv_pct", "wtwnu_cv_pct", "wiwnu_cv_mean_pct"):
        assert got[k] == pytest.approx(ref_sum[k], rel=1e-9)


def test_pause_really_suspends_the_worker(tmp_path):
    jm = JobManager(tmp_path)
    jid = jm.submit(_cfg(80))
    _wait_state(jm, jid, {"running"})
    time.sleep(0.5)
    jm.pause(jid)
    assert jm.status(jid)["state"] == "paused"
    f1 = jm.status(jid)["fraction"]
    time.sleep(1.2)
    assert jm.status(jid)["fraction"] == f1                   # no progress while SIGSTOPped
    jm.resume_paused(jid)
    assert jm.wait(jid, 120)["state"] == "completed"


def test_invalid_config_fails_cleanly(tmp_path):
    jm = JobManager(tmp_path)
    c = _cfg(5)
    d = c.to_json()
    jid = "run_bad"
    (tmp_path / jid).mkdir()
    d["process"]["temperature_K"] = 5.0
    (tmp_path / jid / "config.json").write_text(json.dumps(d))
    import subprocess, sys
    r = subprocess.run([sys.executable, "-m", "cvdstudio.worker", str(tmp_path / jid)], cwd=str(__import__("pathlib").Path(__file__).resolve().parent.parent))
    assert r.returncode != 0 or json.loads((tmp_path / jid / "status.json").read_text())["state"] == "failed"


# ------------------------------------------------------------------------------- API
@pytest.fixture(scope="module")
def client(tmp_path_factory):
    app = create_app(tmp_path_factory.mktemp("data"))
    with TestClient(app) as c:
        yield c


@pytest.fixture(scope="module")
def project(client):
    r = client.post("/api/projects", json={"library_id": "vertical_lpcvd_6", "name": "api test"})
    assert r.status_code == 200
    return r.json()


@pytest.fixture(scope="module")
def run(client, project):
    pid = project["id"]
    r = client.post(f"/api/projects/{pid}/runs", json={"label": "t", "solver": {"n_time_steps": 12, "run_sweep": True, "sweep_n": 3}})
    assert r.status_code == 200, r.text
    rid = r.json()["run_id"]
    t0 = time.time()
    while time.time() - t0 < 180:
        s = client.get(f"/api/projects/{pid}/runs/{rid}").json()["status"]
        if s["state"] in ("completed", "failed"):
            break
        time.sleep(0.2)
    assert s["state"] == "completed", s
    return rid


def test_library_materials_physics_endpoints(client):
    lib = client.get("/api/library").json()
    assert {r["id"] for r in lib["reactors"]} >= {"vertical_lpcvd_6", "horizontal_lpcvd_25"}
    m = client.get("/api/materials").json()
    assert "poly_si" in m["films"] and m["films"]["poly_si"]["kinetics_confidence"] == "calibration"
    g = client.get("/api/gas-properties", params={"T": 850, "P": 1000}).json()
    assert 3e-5 < g["pure"]["N2"]["mu_Pa_s"] < 4e-5
    assert client.get("/api/physics").json()["solution_class"].startswith("Reduced-order")


def test_project_config_and_geometry_updates(client, project):
    pid = project["id"]
    r = client.patch(f"/api/projects/{pid}/config", json={"process": {"temperature_K": 880.0}})
    assert r.status_code == 200 and r.json()["process"]["temperature_K"] == 880.0
    assert client.patch(f"/api/projects/{pid}/config", json={"process": {"temperature_K": 5.0}}).status_code == 422
    r = client.put(f"/api/projects/{pid}/reactor", json={"n_wafers": 8})
    assert r.status_code == 200
    body = r.json()
    assert len([c for c in body["assembly"]["components"] if c["kind"] == "wafer"]) == 8
    assert body["solver_domain"]["n_wafers"] == 8
    assert client.put(f"/api/projects/{pid}/reactor", json={"tube_inner_radius_m": 0.155}).status_code == 422
    client.put(f"/api/projects/{pid}/reactor", json={"n_wafers": 6})
    client.patch(f"/api/projects/{pid}/config", json={"process": {"temperature_K": 850.0}})


def test_wafer_selection_visibility_state_persist(client, project):
    pid = project["id"]
    r = client.post(f"/api/projects/{pid}/components/state",
                    json={"updates": [{"id": "wafer_2", "selected": True}, {"id": "wafer_4", "selected": True},
                                      {"id": "wafer_3", "visible": False}], "exclusive_selection": True})
    assert r.json()["selected"] == ["wafer_2", "wafer_4"]
    comps = {c["id"]: c for c in client.get(f"/api/projects/{pid}").json()["assembly"]["components"]}
    assert comps["wafer_2"]["selected"] and comps["wafer_4"]["selected"] and not comps["wafer_1"]["selected"]
    assert comps["wafer_3"]["visible"] is False
    assert client.post(f"/api/projects/{pid}/components/state", json={"updates": [{"id": "nope", "visible": False}]}).status_code == 404
    client.post(f"/api/projects/{pid}/components/state", json={"updates": [{"id": "wafer_3", "visible": True}], "exclusive_selection": True})


def test_add_and_delete_user_component(client, project):
    pid = project["id"]
    r = client.post(f"/api/projects/{pid}/components", json={"template": "baffle_disc", "parent_id": "process_chamber"})
    assert r.status_code == 200 and r.json()["props"]["solver_included"] is False
    cid = r.json()["id"]
    assert client.delete(f"/api/projects/{pid}/components/wafer_1").status_code == 409
    assert client.delete(f"/api/projects/{pid}/components/{cid}").status_code == 200


def test_mesh_generation_and_retrieval(client, project):
    pid = project["id"]
    r = client.post(f"/api/projects/{pid}/mesh")
    assert r.status_code == 200
    s = r.json()["stats"]
    assert s["n_elements"] > 100 and s["quality_min"] > 0.3
    g = client.get(f"/api/projects/{pid}/mesh").json()
    assert len(g["mesh2d"]["quality"]) == s["n_elements"]


def test_results_fields_plots_probe_consistency(client, project, run):
    pid = project["id"]
    base = f"/api/projects/{pid}/runs/{run}"
    summ = client.get(base + "/summary").json()
    assert summ["summary"]["mean_thickness_nm"] > 0
    for name in ("temperature", "film_thickness", "pressure", "velocity", "concentration", "deposition_rate", "mesh_quality"):
        f = client.get(f"{base}/fields/{name}").json()
        assert f["unit"] and f["min"] <= f["max"] and "reduced-order" in f["solution_class"].lower()
    ft = client.get(base + "/fields/film_thickness").json()
    plots = client.get(base + "/plots", params={"wafers": "1,3"}).json()
    # plot data == field data (single source of truth)
    assert np.allclose(plots["radial"]["wafer_3"]["thickness_nm"], np.array(ft["front"])[2])
    assert ft["min"] == pytest.approx(summ["summary"]["min_thickness_nm"], rel=1e-9) or ft["min"] <= summ["summary"]["min_thickness_nm"]
    # growth endpoint matches the summary
    assert plots["growth"]["stack_mean_nm"][-1] == pytest.approx(summ["summary"]["mean_thickness_nm"], rel=1e-9)
    assert plots["sweep"] is not None and np.array(plots["sweep"]["cv_total_pct"]).shape == (3, 3)
    # probe returns values with provenance
    pr = client.get(base + "/probe", params={"r_mm": 0.0, "z_mm": summ["per_wafer"][1]["z_m"] * 1e3}).json()
    assert pr["nearest_wafer"] == 2 and pr["pressure_Pa"] > 0 and pr["temperature_K"] == pytest.approx(850.0, rel=1e-3)
    assert pr["film_thickness_nm"] == pytest.approx(plots["wafers"]["wafer_2"]["front_nm"][0], rel=0.02)
    assert client.get(base + "/fields/bogus").status_code == 404


def test_2d_3d_switching_is_view_state_only(client, project, run):
    """2D/3D toggling is persisted as UI state; it must not touch runs or results."""
    pid = project["id"]
    before = client.get(f"/api/projects/{pid}/runs/{run}/summary").json()["summary"]
    for mode in ("2d", "3d", "2d", "3d"):
        assert client.patch(f"/api/projects/{pid}/config", json={"ui": {"view_mode": mode}}).json()["ui"]["view_mode"] == mode
    assert client.get(f"/api/projects/{pid}/runs/{run}/summary").json()["summary"] == before


def test_reports_all_formats(client, project, run):
    pid = project["id"]
    base = f"/api/projects/{pid}/runs/{run}/report"
    html = client.get(base, params={"fmt": "html"})
    assert html.status_code == 200 and b"data:image/png;base64" in html.content and b"Solution class" in html.content
    pdf = client.get(base, params={"fmt": "pdf"})
    assert pdf.content[:4] == b"%PDF" and len(pdf.content) > 5000
    md = client.get(base, params={"fmt": "md"}).text
    assert "Governing equations" in md and "calibration" in md
    js = client.get(base, params={"fmt": "json"}).json()
    assert js["summary"]["mean_thickness_nm"] == pytest.approx(client.get(f"/api/projects/{pid}/runs/{run}/summary").json()["summary"]["mean_thickness_nm"])
    assert client.get(base, params={"fmt": "docx"}).status_code == 400


def test_save_open_export_roundtrip_preserves_runs_and_results(client, project, run):
    pid = project["id"]
    r = client.post(f"/api/projects/{pid}/save-as", json={"filename": "api_roundtrip"})
    assert r.status_code == 200
    r = client.post("/api/projects/open-file", json={"filename": "api_roundtrip.cvdproj"})
    assert r.status_code == 200
    npid = r.json()["project"]["id"]
    assert npid != pid
    assert [x["id"] for x in r.json()["project"]["runs"]] == [x["id"] for x in client.get(f"/api/projects/{pid}").json()["runs"]]
    a = client.get(f"/api/projects/{pid}/runs/{run}/summary").json()["summary"]
    b = client.get(f"/api/projects/{npid}/runs/{run}/summary").json()["summary"]
    assert a == b
    exp = client.get(f"/api/projects/{pid}/export")
    assert exp.status_code == 200 and zipfile.ZipFile(io.BytesIO(exp.content)).testzip() is None
    up = client.post("/api/projects/open", files={"file": ("x.cvdproj", exp.content)})
    assert up.status_code == 200
    assert client.post("/api/projects/open", files={"file": ("x.cvdproj", b"junk")}).status_code == 422


def test_import_cad_msh_vtk_yaml(client, project, tmp_path):
    pid = project["id"]
    # STL
    box = trimesh.creation.box(extents=(20, 20, 20))
    r = client.post(f"/api/projects/{pid}/import", files={"file": ("part.stl", box.export(file_type="stl"))})
    assert r.status_code == 200, r.text
    comps = r.json()["project"]["assembly"]["components"]
    imp = [c for c in comps if c["kind"] == "imported" and c["geometry"]]
    assert imp and imp[0]["geometry"]["type"] == "mesh"
    surf = client.get(f"/api/projects/{pid}/assets/{imp[0]['geometry']['asset']}").json()
    assert len(surf["faces"]) == 12
    # unsupported + empty
    assert client.post(f"/api/projects/{pid}/import", files={"file": ("a.xyz", b"123")}).status_code == 415
    assert client.post(f"/api/projects/{pid}/import", files={"file": ("e.stl", b"")}).status_code == 400
    # gmsh msh via real gmsh
    import gmsh
    gmsh.initialize(interruptible=False); gmsh.option.setNumber("General.Terminal", 0)
    gmsh.model.add("b"); gmsh.model.occ.addBox(0, 0, 0, 1, 1, 1); gmsh.model.occ.synchronize(); gmsh.model.mesh.generate(3)
    gmsh.write(str(tmp_path / "box.msh")); gmsh.finalize()
    r = client.post(f"/api/projects/{pid}/import", files={"file": ("box.msh", (tmp_path / "box.msh").read_bytes())})
    assert r.status_code == 200 and r.json()["import"]["kind"] == "gmsh_mesh" and r.json()["import"]["cell_counts"].get("tetra", 0) > 0
    # vtu result
    import meshio
    pts = np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0], [0, 0, 1]], float)
    meshio.write(str(tmp_path / "r.vtu"), meshio.Mesh(pts, [("tetra", np.array([[0, 1, 2, 3]]))], point_data={"T": np.array([300., 400., 500., 600.])}))
    r = client.post(f"/api/projects/{pid}/import", files={"file": ("r.vtu", (tmp_path / "r.vtu").read_bytes())})
    assert r.status_code == 200 and r.json()["import"]["fields"]["T"]["max"] == 600.0
    rid = r.json()["import"]["id"]
    f = client.get(f"/api/projects/{pid}/imports/{rid}/surface", params={"field": "T"}).json()
    assert f["field"]["min"] == 300.0 and len(f["faces"]) == 4
    # yaml config
    yaml_txt = b"process:\n  temperature_K: 910\n  pressure_Pa: 1500\nreactor:\n  n_wafers: 7\n"
    r = client.post(f"/api/projects/{pid}/import", files={"file": ("cfg.yaml", yaml_txt)})
    assert r.status_code == 200
    p = r.json()["project"]
    assert p["process"]["temperature_K"] == 910 and p["reactor"]["n_wafers"] == 7
    assert client.post(f"/api/projects/{pid}/import", files={"file": ("bad.yaml", b"foo: 1")}).status_code == 422


def test_invalid_run_requests_rejected(client, project):
    pid = project["id"]
    assert client.post(f"/api/projects/{pid}/runs", json={"process": {"temperature_K": 10}}).status_code == 422
    assert client.get(f"/api/projects/{pid}/runs/run_nope").status_code == 404
    assert client.get("/api/projects/doesnotexist").status_code == 404
