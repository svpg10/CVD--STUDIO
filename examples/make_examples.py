"""Regenerates the example .cvdproj files by driving the real API (each includes a completed run).
Usage: start the backend, then `python examples/make_examples.py [http://127.0.0.1:8000]`."""
import sys, time, httpx

base = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000"
c = httpx.Client(base_url=base, timeout=600)

def build(library_id, name, process, out, solver=None):
    pid = c.post("/api/projects", json={"library_id": library_id, "name": name}).json()["id"]
    c.patch(f"/api/projects/{pid}/config", json={"process": process, **({"solver": solver} if solver else {})}).raise_for_status()
    rid = c.post(f"/api/projects/{pid}/runs", json={"label": name}).json()["run_id"]
    while (st := c.get(f"/api/projects/{pid}/runs/{rid}").json()["status"])["state"] in ("queued", "running"):
        time.sleep(1)
    assert st["state"] == "completed", st
    with open(out, "wb") as f:
        f.write(c.get(f"/api/projects/{pid}/export").content)
    s = c.get(f"/api/projects/{pid}/runs/{rid}/summary").json()["summary"]
    print(f"{out}: mean {s['mean_thickness_nm']:.1f} nm, CV {s['uniformity_cv_pct']:.2f} %")
    c.delete(f"/api/projects/{pid}")

build("vertical_lpcvd_6", "Vertical 6-wafer poly-Si (default process)", {}, "examples/vertical_6wafer_polysi.cvdproj")
build("vertical_lpcvd_6", "Vertical 6-wafer, +/-15 K zone profile",
      {"zone_offsets_K": [15, 0, -15], "temperature_K": 830, "pressure_Pa": 600}, "examples/vertical_6wafer_zone_tilt.cvdproj")
build("horizontal_lpcvd_6", "Horizontal 6-wafer poly-Si", {"temperature_K": 860, "pressure_Pa": 800}, "examples/horizontal_6wafer_polysi.cvdproj")
