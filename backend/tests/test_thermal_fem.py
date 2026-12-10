"""Numerical verification of the FEM kernel against analytic solutions + mesh-refinement order."""
import numpy as np

from cvdstudio import thermal as th
from cvdstudio.meshing import generate_rect_mesh, mesh_stats, triangle_quality


def _annulus_error(h):
    r1, r2, T1, T2, k = 0.05, 0.15, 400.0, 900.0, 3.0
    mesh = generate_rect_mesh(r1, r2, 0.0, 0.1, h, h, refine_edge=False)
    K = th.stiffness(mesh, np.full(len(mesh.tris), k), np.full(len(mesh.tris), k))
    n = mesh.nodes
    inner = np.where(np.isclose(n[:, 0], r1))[0]
    outer = np.where(np.isclose(n[:, 0], r2))[0]
    nodes = np.concatenate([inner, outer])
    vals = np.concatenate([np.full(len(inner), T1), np.full(len(outer), T2)])
    T = th.solve_dirichlet(K, np.zeros(len(n)), nodes, vals)
    exact = T1 + (T2 - T1) * np.log(n[:, 0] / r1) / np.log(r2 / r1)
    return np.max(np.abs(T - exact)), mesh


def test_annulus_conduction_matches_analytic_and_converges():
    e1, m1 = _annulus_error(0.02)
    e2, m2 = _annulus_error(0.01)
    e3, _ = _annulus_error(0.005)
    assert e3 < 0.5   # K, on a 500 K span
    assert e2 < e1 and e3 < e2
    order = np.log(e1 / e3) / np.log(4.0)   # h reduced 4x
    assert order > 1.5, f"observed convergence order {order:.2f}"


def test_disc_with_heat_source_axis_symmetry():
    """T(r) = Tw + q (R^2 - r^2) / (4 k): exercises the source term and the r=0 axis."""
    R, k, q, Tw = 0.1, 2.0, 5.0e4, 600.0
    mesh = generate_rect_mesh(0.0, R, 0.0, 0.05, 0.004, 0.004, refine_edge=False)
    ne = len(mesh.tris)
    K = th.stiffness(mesh, np.full(ne, k), np.full(ne, k))
    f = th.source_vector(mesh, np.full(ne, q))
    edge = np.where(np.isclose(mesh.nodes[:, 0], R))[0]
    T = th.solve_dirichlet(K, f, edge, np.full(len(edge), Tw))
    r = mesh.nodes[:, 0]
    exact = Tw + q * (R ** 2 - r ** 2) / (4 * k)
    assert np.max(np.abs(T - exact)) / (exact.max() - Tw) < 5e-3


def test_energy_conservation_with_robin_boundary():
    """Uniform source + Robin edge: heat generated = heat leaving through the Robin boundary."""
    R, L, k, q, h, Tinf = 0.1, 0.05, 2.0, 2.0e4, 40.0, 500.0
    mesh = generate_rect_mesh(0.0, R, 0.0, L, 0.005, 0.005, refine_edge=False)
    ne = len(mesh.tris)
    K = th.stiffness(mesh, np.full(ne, k), np.full(ne, k))
    f = th.source_vector(mesh, np.full(ne, q))
    segs = th.classify_edges(mesh, th.boundary_edges(mesh))["edge"]
    Kr, fr = th.robin_terms(mesh, segs, np.full(len(segs), h), np.full(len(mesh.nodes), Tinf))
    T = __import__("scipy.sparse.linalg", fromlist=["spsolve"]).spsolve((K + Kr).tocsc(), f + fr)
    generated = q * np.pi * R ** 2 * L
    removed = 2 * np.pi * np.sum(Kr @ T - fr)
    assert abs(generated - removed) / generated < 1e-10


def test_mesh_quality_is_reasonable():
    mesh = generate_rect_mesh(0.0, 0.15, 0.0, 0.2, 0.012, 0.004)
    q = triangle_quality(mesh)
    s = mesh_stats(mesh)
    assert q.min() > 0.4 and 0 < q.max() <= 1.0 + 1e-9
    assert s["n_elements"] > 100 and abs(s["area_total_m2"] - 0.15 * 0.2) < 1e-12
