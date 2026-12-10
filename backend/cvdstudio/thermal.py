"""Heat-transfer module: axisymmetric finite-element conduction in the homogenised wafer stack.

Governing equation (steady / transient, axisymmetric (r, z), P1 Galerkin FEM):

    (rho c)_eff dT/dt = (1/r) d/dr( r k_r dT/dr ) + d/dz( k_z dT/dz ) + q

Homogenised stack (pitch p, wafer thickness t, gap h = p - t):
    k_r  = (k_Si t + k_g h) / p                                  (parallel: wafer + gas)
    k_z  = p / ( t / k_Si + 1 / (h_rad + k_g / h) )              (series: wafer + radiating gas gap)
    h_rad = 4 sigma T^3 / (2/eps_w - 1)                          (infinite parallel gray plates, linearised)
    (rho c)_eff = (rho_Si c_Si t + rho_g c_g h) / p
Boundary conditions
    r = 0           : symmetry (natural)
    r = R_wafer     : Robin, q = h_edge (T_wall(z) - T); h_edge = h_rad,cyl + h_cond,cyl
                      h_rad,cyl = sigma (Tw^2+T^2)(Tw+T) f / (1/eps_s + (R_s/R_t)(1/eps_w - 1))   (concentric cylinders)
                      h_cond,cyl = k_g / (R_s ln(R_t/R_s))
    z = z_lo, z_hi  : Robin to the wall-temperature profile evaluated at the end plane
Heater zones impose a wall-temperature *setpoint profile* (ideal controller). Heat of reaction is neglected.
This is a conduction/effective-radiation model of a *homogenised* stack, not a full 3D radiative CFD solution.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import scipy.sparse as sp
import scipy.sparse.linalg as spla

from . import gasprops
from .materials import silicon_cp, silicon_k, SOLIDS
from .meshing import Mesh2D
from .units import SIGMA_SB


def wall_temperature(z, edges, setpoints, blend, T_flange, decay):
    z = np.asarray(z, dtype=float)
    edges = np.asarray(edges, dtype=float)
    spt = np.asarray(setpoints, dtype=float)
    nz = len(spt)
    idx = np.clip(np.searchsorted(edges, z, side="right") - 1, 0, nz - 1)
    T = spt[idx].astype(float)
    for k in range(1, nz):
        e = edges[k]
        s = np.clip((z - (e - 0.5 * blend)) / blend, 0.0, 1.0)
        s = s * s * (3.0 - 2.0 * s)
        mask = (z > e - 0.5 * blend) & (z < e + 0.5 * blend)
        T = np.where(mask, spt[k - 1] * (1 - s) + spt[k] * s, T)
    below = z < edges[0]
    above = z > edges[-1]
    d = np.where(below, edges[0] - z, z - edges[-1])
    Te = np.where(below, spt[0], spt[-1])
    return np.where(below | above, T_flange + (Te - T_flange) * np.exp(-d / decay), T)


# ------------------------------------------------------------------ FEM primitives
def _geom(mesh: Mesh2D):
    p = mesh.nodes[mesh.tris]
    r, z = p[:, :, 0], p[:, :, 1]
    b = np.stack([z[:, 1] - z[:, 2], z[:, 2] - z[:, 0], z[:, 0] - z[:, 1]], axis=1)
    c = np.stack([r[:, 2] - r[:, 1], r[:, 0] - r[:, 2], r[:, 1] - r[:, 0]], axis=1)
    A = 0.5 * (b[:, 0] * c[:, 1] - b[:, 1] * c[:, 0])  # signed (>0 for CCW)
    rc = r.mean(axis=1)
    return b, c, np.abs(A), rc


def stiffness(mesh: Mesh2D, kr_el, kz_el) -> sp.csr_matrix:
    b, c, A, rc = _geom(mesh)
    w = (rc / (4.0 * A))
    ke = (kr_el * w)[:, None, None] * b[:, :, None] * b[:, None, :] + (kz_el * w)[:, None, None] * c[:, :, None] * c[:, None, :]
    I = np.repeat(mesh.tris[:, :, None], 3, axis=2).ravel()
    J = np.repeat(mesh.tris[:, None, :], 3, axis=1).ravel()
    return sp.csr_matrix((ke.ravel(), (I, J)), shape=(len(mesh.nodes),) * 2)


def mass(mesh: Mesh2D, rhoc_el) -> sp.csr_matrix:
    _, _, A, rc = _geom(mesh)
    me = (rhoc_el * rc * A / 12.0)[:, None, None] * (np.ones((3, 3)) + np.eye(3))[None]
    I = np.repeat(mesh.tris[:, :, None], 3, axis=2).ravel()
    J = np.repeat(mesh.tris[:, None, :], 3, axis=1).ravel()
    return sp.csr_matrix((me.ravel(), (I, J)), shape=(len(mesh.nodes),) * 2)


def source_vector(mesh: Mesh2D, q_el) -> np.ndarray:
    _, _, A, rc = _geom(mesh)
    f = np.zeros(len(mesh.nodes))
    contrib = np.repeat((q_el * rc * A / 3.0)[:, None], 3, axis=1)
    np.add.at(f, mesh.tris, contrib)
    return f


def boundary_edges(mesh: Mesh2D) -> np.ndarray:
    """Edges that belong to exactly one triangle."""
    t = mesh.tris
    e = np.concatenate([t[:, [0, 1]], t[:, [1, 2]], t[:, [2, 0]]])
    es = np.sort(e, axis=1)
    key = es[:, 0].astype(np.int64) * (len(mesh.nodes) + 1) + es[:, 1]
    uniq, inv, cnt = np.unique(key, return_inverse=True, return_counts=True)
    return es[cnt[inv] == 1]


def classify_edges(mesh: Mesh2D, edges: np.ndarray, tol: float | None = None) -> dict[str, np.ndarray]:
    n = mesh.nodes
    r_min, r_max = n[:, 0].min(), n[:, 0].max()
    z_min, z_max = n[:, 1].min(), n[:, 1].max()
    tol = tol if tol is not None else 1e-9 * max(r_max, z_max)
    out = {"axis": [], "edge": [], "bottom": [], "top": [], "inner": []}
    for a, b in edges:
        ra, rb, za, zb = n[a, 0], n[b, 0], n[a, 1], n[b, 1]
        if abs(ra - r_max) < tol and abs(rb - r_max) < tol:
            out["edge"].append((a, b))
        elif abs(ra - r_min) < tol and abs(rb - r_min) < tol:
            out["axis" if r_min < 1e-12 else "inner"].append((a, b))
        elif abs(za - z_min) < tol and abs(zb - z_min) < tol:
            out["bottom"].append((a, b))
        elif abs(za - z_max) < tol and abs(zb - z_max) < tol:
            out["top"].append((a, b))
    return {k: np.array(v, dtype=np.int64).reshape(-1, 2) for k, v in out.items()}


def robin_terms(mesh: Mesh2D, segs: np.ndarray, h_seg: np.ndarray, Tinf_nodes: np.ndarray):
    """Robin contribution  +int h (T - Tinf) v r ds  -> (K_robin, f_robin) with consistent edge integration."""
    if len(segs) == 0:
        n = len(mesh.nodes)
        return sp.csr_matrix((n, n)), np.zeros(n)
    a, b = segs[:, 0], segs[:, 1]
    pa, pb = mesh.nodes[a], mesh.nodes[b]
    L = np.linalg.norm(pb - pa, axis=1)
    rm = 0.5 * (pa[:, 0] + pb[:, 0])
    coef = h_seg * rm * L / 6.0
    I = np.stack([a, a, b, b], axis=1).ravel()
    J = np.stack([a, b, a, b], axis=1).ravel()
    V = np.stack([2 * coef, coef, coef, 2 * coef], axis=1).ravel()
    n = len(mesh.nodes)
    K = sp.csr_matrix((V, (I, J)), shape=(n, n))
    f = np.zeros(n)
    np.add.at(f, a, coef * (2 * Tinf_nodes[a] + Tinf_nodes[b]))
    np.add.at(f, b, coef * (Tinf_nodes[a] + 2 * Tinf_nodes[b]))
    return K, f


def solve_dirichlet(Kmat: sp.csr_matrix, f: np.ndarray, nodes: np.ndarray, values: np.ndarray) -> np.ndarray:
    n = Kmat.shape[0]
    fixed = np.zeros(n, dtype=bool)
    fixed[nodes] = True
    T = np.zeros(n)
    T[nodes] = values
    free = ~fixed
    rhs = f[free] - Kmat[free][:, fixed] @ T[fixed]
    T[free] = spla.spsolve(Kmat[free][:, free].tocsc(), rhs)
    return T


# ------------------------------------------------------------------ stack thermal model
@dataclass
class ThermalState:
    T: np.ndarray
    residual_history: list[float] = field(default_factory=list)


class StackThermalModel:
    def __init__(self, mesh: Mesh2D, domain, process, physics):
        self.mesh = mesh
        self.dom = domain
        self.proc = process
        self.phys = physics
        edges = boundary_edges(mesh)
        self.segs = classify_edges(mesh, edges)
        self.zone_T = [process.temperature_K + (process.zone_offsets_K[k] if k < len(process.zone_offsets_K) else 0.0)
                       for k in range(len(domain.zone_edges) - 1)]
        self.p = domain.pitch
        self.t = domain.wafer_thickness
        self.h = domain.gap_height
        self.x_p = process.precursor_flow_sccm / max(process.precursor_flow_sccm + process.carrier_flow_sccm, 1e-12)
        self.xs = {"SiH4": self.x_p, "N2": 1.0 - self.x_p}
        self.cen = mesh.nodes[mesh.tris].mean(axis=1)

    def Tw(self, z):
        return wall_temperature(z, self.dom.zone_edges, self.zone_T, self.phys.zone_blend_m,
                                self.phys.flange_temperature_K, self.phys.end_decay_m)

    def properties(self, T_el):
        eps = self.phys.wafer_emissivity
        kSi = silicon_k(T_el)
        kg = gasprops.mixture(T_el, self.xs)["k"]
        hrad = 4.0 * SIGMA_SB * T_el ** 3 / (2.0 / eps - 1.0)
        kr = (kSi * self.t + kg * self.h) / self.p
        kz = self.p / (self.t / kSi + 1.0 / (hrad + kg / self.h))
        rhoc = (SOLIDS["silicon"]["rho"] * silicon_cp(T_el) * self.t) / self.p
        return kr, kz, rhoc

    def _h_seg(self, segs, T_nodes, Tw_nodes):
        Rs, Rt = self.dom.wafer_radius, self.dom.tube_radius
        eps_s, eps_w = self.phys.wafer_emissivity, self.phys.wall_emissivity
        Ts = 0.5 * (T_nodes[segs[:, 0]] + T_nodes[segs[:, 1]])
        Tw = 0.5 * (Tw_nodes[segs[:, 0]] + Tw_nodes[segs[:, 1]])
        e_eff = 1.0 / (1.0 / eps_s + (Rs / Rt) * (1.0 / eps_w - 1.0))
        hr = SIGMA_SB * e_eff * self.phys.stack_edge_view_factor * (Tw ** 2 + Ts ** 2) * (Tw + Ts)
        kg = gasprops.mixture(0.5 * (Ts + Tw), self.xs)["k"]
        hc = kg / (Rs * np.log(Rt / Rs))
        return hr + hc

    def _system(self, T_iter, T_prev, dt):
        mesh = self.mesh
        T_el = T_iter[mesh.tris].mean(axis=1)
        kr, kz, rhoc = self.properties(T_el)
        K = stiffness(mesh, kr, kz)
        n = len(mesh.nodes)
        f = np.zeros(n)
        Tw_nodes = self.Tw(mesh.nodes[:, 1])
        for name in ("edge", "bottom", "top"):
            segs = self.segs[name]
            if len(segs) == 0:
                continue
            if name == "edge":
                Tinf = Tw_nodes
            else:
                z_end = mesh.nodes[segs[0, 0], 1]
                Tinf = np.full(n, float(self.Tw(z_end)))
            h = self._h_seg(segs, T_iter, Tinf if name == "edge" else Tinf)
            Kr, fr = robin_terms(mesh, segs, h, Tinf)
            K = K + Kr
            f = f + fr
        if dt is not None:
            M = mass(mesh, rhoc)
            K = K + M / dt
            f = f + (M @ T_prev) / dt
        return K.tocsr(), f

    def solve(self, T_prev: np.ndarray, dt: float | None, tol: float, max_iter: int, T_guess=None) -> ThermalState:
        T = (T_guess if T_guess is not None else T_prev).copy()
        hist: list[float] = []
        for _ in range(max_iter):
            A, b = self._system(T, T_prev, dt)
            res = np.linalg.norm(A @ T - b) / max(np.linalg.norm(b), 1e-30)
            hist.append(float(res))
            if res < tol:
                break
            T = spla.spsolve(A.tocsc(), b)
        return ThermalState(T=T, residual_history=hist)

    def boundary_heat_flow(self, T: np.ndarray) -> dict[str, float]:
        """Net heat inflow [W] through each Robin boundary (integral of h (Tinf - T) r ds * 2 pi)."""
        out = {}
        n = len(self.mesh.nodes)
        Tw_nodes = self.Tw(self.mesh.nodes[:, 1])
        for name in ("edge", "bottom", "top"):
            segs = self.segs[name]
            if len(segs) == 0:
                out[name] = 0.0
                continue
            Tinf = Tw_nodes if name == "edge" else np.full(n, float(self.Tw(self.mesh.nodes[segs[0, 0], 1])))
            h = self._h_seg(segs, T, Tinf)
            Kr, fr = robin_terms(self.mesh, segs, h, Tinf)
            out[name] = float(2 * np.pi * np.sum(fr - Kr @ T))
        return out
