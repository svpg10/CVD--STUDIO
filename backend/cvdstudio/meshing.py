"""Mesh generation (Gmsh) and quality inspection.

2D axisymmetric (r, z) triangular meshes drive the finite-element thermal solver.
An optional 3D tetrahedral mesh of the annular gas domain is generated for inspection only
(it is *not* used by the reduced-order solver and is labelled as such).
"""
from __future__ import annotations

import threading
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from .schemas import MeshSettings

_GMSH_LOCK = threading.Lock()


@dataclass
class Mesh2D:
    nodes: np.ndarray   # (n, 2)  columns: r, z   [m]
    tris: np.ndarray    # (m, 3)  int
    description: str = "2D axisymmetric (r,z) triangular mesh"

    def areas(self) -> np.ndarray:
        p = self.nodes[self.tris]
        return 0.5 * np.abs((p[:, 1, 0] - p[:, 0, 0]) * (p[:, 2, 1] - p[:, 0, 1])
                            - (p[:, 2, 0] - p[:, 0, 0]) * (p[:, 1, 1] - p[:, 0, 1]))


def triangle_quality(mesh: Mesh2D) -> np.ndarray:
    """Normalised radius-ratio quality q = 4*sqrt(3)*A / (l1^2 + l2^2 + l3^2); equilateral = 1, degenerate -> 0."""
    p = mesh.nodes[mesh.tris]
    l2 = ((p[:, 1] - p[:, 0]) ** 2).sum(1) + ((p[:, 2] - p[:, 1]) ** 2).sum(1) + ((p[:, 0] - p[:, 2]) ** 2).sum(1)
    return 4.0 * np.sqrt(3.0) * mesh.areas() / l2


def min_angle_deg(mesh: Mesh2D) -> np.ndarray:
    p = mesh.nodes[mesh.tris]
    ang = []
    for a, b, c in ((0, 1, 2), (1, 2, 0), (2, 0, 1)):
        u, v = p[:, b] - p[:, a], p[:, c] - p[:, a]
        cosang = (u * v).sum(1) / (np.linalg.norm(u, axis=1) * np.linalg.norm(v, axis=1))
        ang.append(np.degrees(np.arccos(np.clip(cosang, -1, 1))))
    return np.min(np.stack(ang), axis=0)


def mesh_stats(mesh: Mesh2D) -> dict:
    q = triangle_quality(mesh)
    return {
        "n_nodes": int(len(mesh.nodes)), "n_elements": int(len(mesh.tris)),
        "quality_min": float(q.min()), "quality_mean": float(q.mean()), "quality_max": float(q.max()),
        "min_angle_deg": float(min_angle_deg(mesh).min()),
        "area_total_m2": float(mesh.areas().sum()),
        "metric": "normalised radius-ratio 4*sqrt(3)*A/sum(l^2); 1 = equilateral",
        "kind": "2D axisymmetric (r,z)",
    }


def generate_rect_mesh(r0: float, r1: float, z0: float, z1: float, base: float, edge: float,
                       refine_edge: bool = True, algorithm: str = "frontal", msh_path: str | None = None) -> Mesh2D:
    """Rectangle r in [r0, r1], z in [z0, z1]; refined toward r = r1 (heated stack edge) and the end faces."""
    import gmsh
    with _GMSH_LOCK:
        gmsh.initialize(interruptible=False)
        try:
            gmsh.option.setNumber("General.Terminal", 0)
            gmsh.model.add("stack")
            geo = gmsh.model.geo
            p1 = geo.addPoint(r0, z0, 0, base)
            p2 = geo.addPoint(r1, z0, 0, base)
            p3 = geo.addPoint(r1, z1, 0, base)
            p4 = geo.addPoint(r0, z1, 0, base)
            l_bot, l_edge, l_top, l_axis = geo.addLine(p1, p2), geo.addLine(p2, p3), geo.addLine(p3, p4), geo.addLine(p4, p1)
            cl = geo.addCurveLoop([l_bot, l_edge, l_top, l_axis])
            geo.addPlaneSurface([cl])
            geo.synchronize()
            if refine_edge:
                fd = gmsh.model.mesh.field.add("Distance")
                gmsh.model.mesh.field.setNumbers(fd, "CurvesList", [l_edge, l_bot, l_top])
                gmsh.model.mesh.field.setNumber(fd, "Sampling", 50)
                ft = gmsh.model.mesh.field.add("Threshold")
                gmsh.model.mesh.field.setNumber(ft, "InField", fd)
                gmsh.model.mesh.field.setNumber(ft, "SizeMin", edge)
                gmsh.model.mesh.field.setNumber(ft, "SizeMax", base)
                gmsh.model.mesh.field.setNumber(ft, "DistMin", 0.5 * edge)
                gmsh.model.mesh.field.setNumber(ft, "DistMax", max(4 * edge, 0.25 * (r1 - r0)))
                gmsh.model.mesh.field.setAsBackgroundMesh(ft)
            gmsh.option.setNumber("Mesh.MeshSizeExtendFromBoundary", 0 if refine_edge else 1)
            gmsh.option.setNumber("Mesh.MeshSizeFromPoints", 0 if refine_edge else 1)
            gmsh.option.setNumber("Mesh.Algorithm", 6 if algorithm == "frontal" else 5)
            gmsh.model.mesh.generate(2)
            if msh_path:
                Path(msh_path).parent.mkdir(parents=True, exist_ok=True)
                gmsh.write(msh_path)
            tags, coords, _ = gmsh.model.mesh.getNodes()
            order = np.argsort(tags)
            tags, coords = tags[order], coords.reshape(-1, 3)[order]
            remap = {int(t): i for i, t in enumerate(tags)}
            etypes, _, enodes = gmsh.model.mesh.getElements(2)
            tri = None
            for et, en in zip(etypes, enodes):
                if et == 2:
                    tri = np.array(en, dtype=np.int64).reshape(-1, 3)
            if tri is None:
                raise RuntimeError("gmsh produced no triangles")
            tri = np.vectorize(remap.__getitem__)(tri)
            nodes = coords[:, :2].copy()
        finally:
            gmsh.finalize()
    # orient counter-clockwise
    p = nodes[tri]
    cross = (p[:, 1, 0] - p[:, 0, 0]) * (p[:, 2, 1] - p[:, 0, 1]) - (p[:, 2, 0] - p[:, 0, 0]) * (p[:, 1, 1] - p[:, 0, 1])
    flip = cross < 0
    tri[flip] = tri[flip][:, [0, 2, 1]]
    return Mesh2D(nodes=nodes, tris=tri)


def stack_mesh(domain, settings: MeshSettings, msh_path: str | None = None) -> Mesh2D:
    """Mesh for the homogenised wafer-stack thermal domain: r in [0, wafer_radius], z in [stack_z_lo, stack_z_hi]."""
    return generate_rect_mesh(0.0, domain.wafer_radius, domain.stack_z_lo, domain.stack_z_hi,
                              settings.base_size_m, settings.edge_size_m, True, settings.algorithm, msh_path)


def read_msh(path: str) -> dict:
    """Import a Gmsh .msh file. Returns nodes + cells by type (inspection / optional solver mesh)."""
    import meshio
    m = meshio.read(path)
    cells = {c.type: np.asarray(c.data) for c in m.cells}
    return {"points": np.asarray(m.points), "cells": cells}


def generate_annulus_3d(r_in: float, r_out: float, length: float, size: float) -> dict:
    """Inspection-only 3D tet mesh of the annular gas region around the wafer stack."""
    import gmsh
    with _GMSH_LOCK:
        gmsh.initialize(interruptible=False)
        try:
            gmsh.option.setNumber("General.Terminal", 0)
            gmsh.model.add("annulus")
            occ = gmsh.model.occ
            outer = occ.addCylinder(0, 0, 0, 0, 0, length, r_out)
            inner = occ.addCylinder(0, 0, 0, 0, 0, length, r_in)
            occ.cut([(3, outer)], [(3, inner)])
            occ.synchronize()
            gmsh.option.setNumber("Mesh.MeshSizeMax", size)
            gmsh.option.setNumber("Mesh.MeshSizeMin", size * 0.5)
            gmsh.model.mesh.generate(3)
            tags, coords, _ = gmsh.model.mesh.getNodes()
            order = np.argsort(tags)
            tags, coords = tags[order], coords.reshape(-1, 3)[order]
            remap = {int(t): i for i, t in enumerate(tags)}
            etypes, etags, enodes = gmsh.model.mesh.getElements(3)
            tets = np.array(enodes[0], dtype=np.int64).reshape(-1, 4)
            tets = np.vectorize(remap.__getitem__)(tets)
            q = np.asarray(gmsh.model.mesh.getElementQualities(list(etags[0]), "minSICN"))
        finally:
            gmsh.finalize()
    return {"nodes": coords, "tets": tets, "quality": q,
            "stats": {"n_nodes": int(len(coords)), "n_elements": int(len(tets)), "quality_min": float(q.min()),
                      "quality_mean": float(q.mean()), "metric": "gmsh minSICN",
                      "kind": "3D tetrahedral — inspection only, not used by the reduced-order solver"}}
