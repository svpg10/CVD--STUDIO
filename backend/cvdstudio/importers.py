"""Non-CAD imports: Gmsh .msh, VTK/VTU result files, JSON/YAML configuration."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import yaml

CONFIG_KEYS = ("reactor", "process", "physics", "mesh", "solver")


def import_msh(path: str) -> dict:
    import meshio
    m = meshio.read(path)
    cells = {c.type: np.asarray(c.data) for c in m.cells}
    pts = np.asarray(m.points)
    diag: list[str] = []
    if not np.isfinite(pts).all():
        diag.append("ERROR non-finite node coordinates")
    dim = 3 if "tetra" in cells or "hexahedron" in cells else 2
    if "triangle" not in cells and "tetra" not in cells and "quad" not in cells:
        diag.append("WARNING no triangle/tetra/quad cells found")
    surf = cells.get("triangle")
    if surf is None and "tetra" in cells:
        # boundary triangles of the tets (faces appearing once)
        t = cells["tetra"]
        f = np.concatenate([t[:, [0, 1, 2]], t[:, [0, 1, 3]], t[:, [0, 2, 3]], t[:, [1, 2, 3]]])
        fs = np.sort(f, axis=1)
        _, inv, cnt = np.unique(fs, axis=0, return_inverse=True, return_counts=True)
        surf = f[cnt[inv.ravel()] == 1]
    return {"kind": "gmsh_mesh", "n_points": int(len(pts)), "cell_counts": {k: int(len(v)) for k, v in cells.items()},
            "dimension": dim, "points": pts, "surface_faces": surf if surf is not None else np.zeros((0, 3), dtype=int),
            "bbox_min": pts.min(axis=0).tolist() if len(pts) else None, "bbox_max": pts.max(axis=0).tolist() if len(pts) else None,
            "diagnostics": diag}


def import_vtk(path: str) -> dict:
    import meshio
    m = meshio.read(path)
    pts = np.asarray(m.points)
    fields = {}
    for name, arr in m.point_data.items():
        a = np.asarray(arr)
        fields[name] = {"location": "point", "shape": list(a.shape), "min": float(np.nanmin(a)), "max": float(np.nanmax(a)),
                        "magnitude": bool(a.ndim > 1), "values": (np.linalg.norm(a, axis=1) if a.ndim > 1 else a)}
    for name, arrs in m.cell_data.items():
        a = np.concatenate([np.asarray(x) for x in arrs])
        fields[name + "[cell]"] = {"location": "cell", "shape": list(a.shape), "min": float(np.nanmin(a)),
                                   "max": float(np.nanmax(a)), "magnitude": False, "values": a}
    cells = {c.type: np.asarray(c.data) for c in m.cells}
    tri = cells.get("triangle")
    if tri is None and "tetra" in cells:
        t = cells["tetra"]
        f = np.concatenate([t[:, [0, 1, 2]], t[:, [0, 1, 3]], t[:, [0, 2, 3]], t[:, [1, 2, 3]]])
        fs = np.sort(f, axis=1)
        _, inv, cnt = np.unique(fs, axis=0, return_inverse=True, return_counts=True)
        tri = f[cnt[inv.ravel()] == 1]
    return {"kind": "vtk_result", "n_points": int(len(pts)), "cell_counts": {k: int(len(v)) for k, v in cells.items()},
            "points": pts, "faces": tri if tri is not None else np.zeros((0, 3), dtype=int), "fields": fields,
            "diagnostics": [] if fields else ["WARNING file contains no point/cell data arrays"]}


def import_config(text: str, filename: str) -> dict:
    """Parse JSON/YAML into validated config sections (any subset of reactor/process/physics/mesh/solver)."""
    ext = Path(filename).suffix.lower()
    try:
        data = yaml.safe_load(text) if ext in (".yaml", ".yml") else json.loads(text)
    except Exception as e:  # noqa: BLE001
        raise ValueError(f"cannot parse {filename}: {e}") from e
    if not isinstance(data, dict):
        raise ValueError("configuration root must be a mapping")
    unknown = [k for k in data if k not in CONFIG_KEYS]
    if unknown and not any(k in data for k in CONFIG_KEYS):
        raise ValueError(f"no recognised sections; expected any of {CONFIG_KEYS}, found {list(data)}")
    return {k: data[k] for k in CONFIG_KEYS if k in data} | {"_ignored": unknown}
