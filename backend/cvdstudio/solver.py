"""Coupled solver orchestration.

Per time step:  transient thermal FEM (Picard on k(T)) -> wafer / wall temperatures -> quasi-steady coupled
flow + species + surface kinetics (fixed-point) -> deposition rate on every wafer face -> thickness accumulation
(trapezoidal in time).  Every number in the result comes from these calculations.

Solution class (reported to the UI, never hidden):
  thermal : 2D axisymmetric (r,z) finite elements on a homogenised wafer stack     [reduced-order]
  flow    : 1D axial annular Poiseuille flow, compressible                        [reduced-order]
  species : 1D radial diffusion-reaction per wafer gap + plug-flow annulus         [reduced-order]
  This is NOT a fully resolved 3D CFD solution.
"""
from __future__ import annotations

import hashlib
import json
import time
from dataclasses import dataclass, field
from typing import Callable

import numpy as np

from . import flow, gasprops, uniformity
from .geometry import SolverDomain, solver_domain
from .kinetics import film_params, rate_constant
from .meshing import Mesh2D, mesh_stats, stack_mesh, triangle_quality
from .schemas import MeshSettings, PhysicsConfig, ProcessParams, ReactorSpec, SolverSettings
from .species import QSContext, qs_solve
from .thermal import StackThermalModel
from .units import R_GAS, sccm_to_mol_s


class Cancelled(Exception):
    pass


@dataclass
class Hooks:
    progress: Callable = lambda frac, msg, **kw: None
    cancelled: Callable[[], bool] = lambda: False
    save_checkpoint: Callable[[dict], None] = lambda d: None
    load_checkpoint: Callable[[], dict | None] = lambda: None


@dataclass
class SimConfig:
    reactor: ReactorSpec
    process: ProcessParams
    physics: PhysicsConfig
    mesh: MeshSettings
    solver: SolverSettings

    def to_json(self) -> dict:
        return {k: getattr(self, k).model_dump(mode="json") for k in ("reactor", "process", "physics", "mesh", "solver")}

    @classmethod
    def from_json(cls, d: dict) -> "SimConfig":
        return cls(ReactorSpec(**d["reactor"]), ProcessParams(**d["process"]), PhysicsConfig(**d["physics"]),
                   MeshSettings(**d["mesh"]), SolverSettings(**d["solver"]))

    def hash(self) -> str:
        return hashlib.sha256(json.dumps(self.to_json(), sort_keys=True).encode()).hexdigest()[:16]


def _tri_interp(mesh: Mesh2D, values: np.ndarray):
    import matplotlib.tri as mtri
    tri = mtri.Triangulation(mesh.nodes[:, 0], mesh.nodes[:, 1], mesh.tris)
    return mtri.LinearTriInterpolator(tri, values)


class _Sampler:
    def __init__(self, mesh: Mesh2D, dom: SolverDomain, rc: np.ndarray):
        self.mesh, self.dom, self.rc = mesh, dom, rc
        self.R = dom.wafer_radius

    def wafer_T(self, T_nodes: np.ndarray) -> np.ndarray:
        it = _tri_interp(self.mesh, T_nodes)
        out = np.empty((self.dom.n_wafers, len(self.rc)))
        for i, zi in enumerate(self.dom.wafer_z):
            out[i] = np.ma.filled(it(self.rc, np.full_like(self.rc, zi)), np.nan)
        if np.isnan(out).any():
            raise RuntimeError("wafer temperature sampling fell outside the mesh")
        return out

    def edge_fun(self, T_nodes: np.ndarray):
        it = _tri_interp(self.mesh, T_nodes)
        z_lo, z_hi = self.dom.stack_z_lo, self.dom.stack_z_hi

        def f(z):
            z = np.clip(np.asarray(z, dtype=float), z_lo + 1e-12, z_hi - 1e-12)
            return np.ma.filled(it(np.full_like(z, self.R * (1 - 1e-9)), z), np.nan)
        return f


def _area_mean(r, t, R):
    w = r / r.sum()
    return float(np.sum(w * t))


def _make_ctx(cfg: SimConfig, dom: SolverDomain, film: dict, tm: StackThermalModel, proc: ProcessParams) -> QSContext:
    Fp0 = sccm_to_mol_s(proc.precursor_flow_sccm)
    Fc = sccm_to_mol_s(proc.carrier_flow_sccm)
    return QSContext(dom=dom, proc=proc, phys=cfg.physics, film=film, nr=cfg.solver.radial_cells, Fp0=Fp0, Fc=Fc,
                     Tw_fun=tm.Tw, coupling_tol=cfg.solver.coupling_tol, coupling_max_iter=cfg.solver.coupling_max_iter)


def run_simulation(cfg: SimConfig, hooks: Hooks | None = None, msh_path: str | None = None) -> dict:
    hooks = hooks or Hooks()
    t_wall0 = time.time()
    rs, proc, phys, ms, ss = cfg.reactor, cfg.process, cfg.physics, cfg.mesh, cfg.solver
    warnings = [d for d in rs.diagnostics() if d.startswith("WARNING")]
    dom = solver_domain(rs)
    film = film_params(proc)
    hooks.progress(0.0, "meshing")
    mesh = stack_mesh(dom, ms, msh_path)
    mstats = mesh_stats(mesh)
    tm = StackThermalModel(mesh, dom, proc, phys)
    ctx = _make_ctx(cfg, dom, film, tm, proc)
    N = ss.n_time_steps
    dt = proc.deposition_time_s / N
    n, nr = dom.n_wafers, ss.radial_cells
    rc = (np.arange(nr) + 0.5) * dom.wafer_radius / nr
    samp = _Sampler(mesh, dom, rc)

    ck = hooks.load_checkpoint()
    if ck is None:
        hooks.progress(0.0, "initial thermal state")
        if proc.initial_temperature_K is None:
            st0 = tm.solve(np.full(len(mesh.nodes), proc.temperature_K), None, ss.picard_tol, ss.picard_max_iter)
            T = st0.T
            e_hist = [list(st0.residual_history)]
        else:
            T = np.full(len(mesh.nodes), float(proc.initial_temperature_K))
            e_hist = [[]]
        qs = qs_solve(ctx, samp.wafer_T(T), samp.edge_fun(T), proc.pressure_Pa)
        thick_f = np.zeros((n, nr))
        thick_b = np.zeros((n, nr))
        t_hist = [0.0]
        ts = {"mean_f": [np.zeros(n)], "mean_b": [np.zeros(n)], "center_f": [np.zeros(n)], "T_wafer_mean": [samp.wafer_T(T).mean(axis=1)],
              "T_center": [samp.wafer_T(T)[:, 0]], "Fp_out": [float(qs["Fp"][-1])]}
        coupling_hist = [list(qs["coupling_hist"])]
        snap_idx = set(np.unique(np.round(np.linspace(0, N, ss.n_snapshots)).astype(int)).tolist())
        snaps = {0: T.copy()}
        hist_idx, hist_f, hist_b = [0], [thick_f.astype(np.float32)], [thick_b.astype(np.float32)]
        k0 = 0
    else:
        T = ck["T"]
        thick_f, thick_b = ck["thick_f"], ck["thick_b"]
        t_hist = list(ck["t_hist"])
        ts = {k: [np.asarray(v) for v in ck["ts_" + k]] for k in ("mean_f", "mean_b", "center_f", "T_wafer_mean", "T_center")}
        ts["Fp_out"] = list(ck["ts_Fp_out"])
        e_hist = [list(h) for h in ck["e_hist"]]
        coupling_hist = [list(h) for h in ck["coupling_hist"]]
        snap_idx = set(np.unique(np.round(np.linspace(0, N, ss.n_snapshots)).astype(int)).tolist())
        snaps = {int(k): v for k, v in ck["snaps"].items()}
        hist_idx, hist_f, hist_b = list(ck["hist_idx"]), list(ck["hist_f"]), list(ck["hist_b"])
        k0 = int(ck["step"])
        qs = qs_solve(ctx, samp.wafer_T(T), samp.edge_fun(T), proc.pressure_Pa)   # state at step k0 (deterministic)
    Gf_prev, Gb_prev = qs["G_front"].copy(), qs["G_back"].copy()
    hist_every = max(1, int(np.ceil(N / 100)))

    for k in range(k0 + 1, N + 1):
        if hooks.cancelled():
            raise Cancelled(f"cancelled at step {k - 1}")
        st = tm.solve(T, dt, ss.picard_tol, ss.picard_max_iter)
        T = st.T
        e_hist.append(list(st.residual_history))
        qs = qs_solve(ctx, samp.wafer_T(T), samp.edge_fun(T), proc.pressure_Pa)
        coupling_hist.append(list(qs["coupling_hist"]))
        thick_f += 0.5 * (Gf_prev + qs["G_front"]) * dt
        thick_b += 0.5 * (Gb_prev + qs["G_back"]) * dt
        Gf_prev, Gb_prev = qs["G_front"].copy(), qs["G_back"].copy()
        t_hist.append(k * dt)
        Tw = samp.wafer_T(T)
        ts["mean_f"].append(np.array([_area_mean(rc, thick_f[i], dom.wafer_radius) for i in range(n)]))
        ts["mean_b"].append(np.array([_area_mean(rc, thick_b[i], dom.wafer_radius) for i in range(n)]))
        ts["center_f"].append(thick_f[:, 0].copy())
        ts["T_wafer_mean"].append(Tw.mean(axis=1))
        ts["T_center"].append(Tw[:, 0].copy())
        ts["Fp_out"].append(float(qs["Fp"][-1]))
        if k in snap_idx:
            snaps[k] = T.copy()
        if k % hist_every == 0 or k == N:
            hist_idx.append(k)
            hist_f.append(thick_f.astype(np.float32))
            hist_b.append(thick_b.astype(np.float32))
        hooks.progress(k / N, f"time step {k}/{N}", step=k, t=k * dt)
        if k % ss.checkpoint_every_steps == 0 and k < N:
            hooks.save_checkpoint({
                "step": k, "T": T, "thick_f": thick_f, "thick_b": thick_b, "t_hist": np.array(t_hist),
                **{"ts_" + kk: np.array(v) for kk, v in ts.items()},
                "e_hist": [list(h) for h in e_hist], "coupling_hist": [list(h) for h in coupling_hist],
                "snaps": {str(kk): v for kk, v in snaps.items()},
                "hist_idx": hist_idx, "hist_f": hist_f, "hist_b": hist_b})

    # ------------------------------------------------------------------ post-processing
    R = dom.wafer_radius
    thick_f_nm, thick_b_nm = thick_f * 1e9, thick_b * 1e9
    per_wafer = []
    for i in range(n):
        sf = uniformity.wafer_stats(rc, thick_f_nm[i], R)
        sb = uniformity.wafer_stats(rc, thick_b_nm[i], R)
        per_wafer.append({"index": i + 1, "id": f"wafer_{i+1}", "z_m": dom.wafer_z[i], "front": sf, "back": sb,
                          "T_mean_K": float(ts["T_wafer_mean"][-1][i]), "T_center_K": float(ts["T_center"][-1][i]),
                          "thiele_modulus_above": float(qs["thiele"][i + 1]) if i + 1 < len(qs["thiele"]) else None})
    wtw = uniformity.wafer_to_wafer([p["front"]["mean"] for p in per_wafer])
    wiw_cv = [p["front"]["cv_pct"] for p in per_wafer]
    total_cv = uniformity.total_cv(rc, thick_f_nm, R)
    mean_thick = float(np.mean([p["front"]["mean"] for p in per_wafer]))
    rate_nm_min = mean_thick / (proc.deposition_time_s / 60.0)
    if qs["flow_diag"]["warnings"]:
        warnings += qs["flow_diag"]["warnings"]
    if abs(qs["mass_balance"]["relative_error"]) > 1e-3:
        warnings.append(f"mass balance error {qs['mass_balance']['relative_error']:.2e} exceeds 1e-3")
    depletion = 1.0 - qs["Fp"][-1] / ctx.Fp0
    if depletion > 0.5:
        warnings.append(f"precursor {100*depletion:.0f}% depleted along the stack: strong wafer-to-wafer non-uniformity expected")

    results: dict = {
        "meta": {
            "created_wall_time_s": time.time() - t_wall0, "config_hash": cfg.hash(),
            "model": {
                "thermal": "2D axisymmetric (r,z) FEM, homogenised wafer stack (reduced-order)",
                "flow": "1D axial annular Poiseuille flow, compressible (reduced-order)",
                "species": "radial diffusion-reaction per wafer gap + plug-flow annulus (reduced-order)",
                "full_3d_cfd": False,
                "axisymmetry_note": "All fields are axisymmetric; 3D displays revolve (r,z) data and carry no azimuthal information.",
            },
            "film": {k: film[k] for k in ("name", "M", "rho", "A", "Ea", "kinetics_source", "kinetics_confidence", "limitations")},
            "mesh": mstats, "warnings": warnings, "n_wafers": n, "n_steps": N, "dt_s": dt,
        },
        "summary": {
            "mean_thickness_nm": mean_thick, "uniformity_cv_pct": total_cv, "deposition_rate_nm_min": rate_nm_min,
            "simulation_time_s": proc.deposition_time_s, "wiwnu_cv_mean_pct": float(np.mean(wiw_cv)),
            "wiwnu_cv_worst_pct": float(np.max(wiw_cv)), "wtwnu_cv_pct": wtw["cv_pct"], "wtwnu_range_pct": wtw["range_pct"],
            "precursor_depletion_pct": float(100 * depletion), "min_thickness_nm": float(thick_f_nm.min()),
            "max_thickness_nm": float(thick_f_nm.max()),
            "uniformity_definition": "CV of front-face thickness over all wafers, area-weighted (within + between wafer)",
        },
        "per_wafer": per_wafer,
        "diagnostics": {"flow": qs["flow_diag"], "mass_balance": qs["mass_balance"], "gap_balance_err": qs["gap_balance_err"],
                        "thiele": qs["thiele"].tolist(), "zone_setpoints_K": tm.zone_T,
                        "thermal_boundary_heat_flow_W": tm.boundary_heat_flow(T)},
    }
    conv = {"energy": [], "coupling": []}
    for s_i, h in enumerate(e_hist):
        for it, r in enumerate(h):
            conv["energy"].append((s_i, it, r))
    for s_i, h in enumerate(coupling_hist):
        for it, r in enumerate(h):
            conv["coupling"].append((s_i, it, r))
    arrays = {
        "mesh_nodes": mesh.nodes, "mesh_tris": mesh.tris, "mesh_quality": triangle_quality(mesh),
        "T_final": T, "snap_steps": np.array(sorted(snaps)), "snap_T": np.stack([snaps[s] for s in sorted(snaps)]),
        "t": np.array(t_hist), "rc": rc, "thick_front_m": thick_f, "thick_back_m": thick_b,
        "G_front": qs["G_front"], "G_back": qs["G_back"], "T_waf_final": samp.wafer_T(T),
        "ts_mean_front_m": np.array(ts["mean_f"]), "ts_mean_back_m": np.array(ts["mean_b"]),
        "ts_center_front_m": np.array(ts["center_f"]), "ts_T_wafer_mean": np.array(ts["T_wafer_mean"]),
        "ts_Fp_out": np.array(ts["Fp_out"]),
        "hist_idx": np.array(hist_idx), "hist_front_m": np.stack(hist_f), "hist_back_m": np.stack(hist_b),
        "z": qs["zf"], "T_ann": qs["T_ann"], "P": qs["P"], "Fp": qs["Fp"], "Ft": qs["Ft"], "C_ann": qs["C_ann"],
        "x_SiH4": qs["x"]["SiH4"], "mu": qs["mu"], "gap_c": qs["gap_c"], "C_eff": qs["C_eff"], "kappa": qs["kappa"],
        "D_gap": qs["D_gap"], "slab_bounds": qs["slab_bounds"],
        "conv_energy": np.array(conv["energy"], dtype=float).reshape(-1, 3),
        "conv_coupling": np.array(conv["coupling"], dtype=float).reshape(-1, 3),
    }
    if "H2" in qs["x"]:
        arrays["x_H2"] = qs["x"]["H2"]
    if ss.run_sweep:
        hooks.progress(1.0, "parameter sweep")
        sweep = run_sweep(cfg, dom, film, mesh, hooks)
        for k, v in sweep.items():
            arrays["sweep_" + k] = np.asarray(v)
    hooks.progress(1.0, "done")
    return {"results": results, "arrays": arrays}


def run_sweep(cfg: SimConfig, dom: SolverDomain, film: dict, mesh: Mesh2D, hooks: Hooks) -> dict:
    """Temperature x pressure sweep of steady-state uniformity (real model evaluations, no surrogate)."""
    ss, proc, phys = cfg.solver, cfg.process, cfg.physics
    Ts = np.linspace(*ss.sweep_T_range_K, ss.sweep_n)
    Ps = np.linspace(*ss.sweep_P_range_Pa, ss.sweep_n)
    nr = ss.radial_cells
    rc = (np.arange(nr) + 0.5) * dom.wafer_radius / nr
    samp = _Sampler(mesh, dom, rc)
    cv_total = np.zeros((len(Ps), len(Ts)))
    wiwnu_c = np.zeros_like(cv_total)
    wtwnu = np.zeros_like(cv_total)
    rate = np.zeros_like(cv_total)
    for j, Tset in enumerate(Ts):
        if hooks.cancelled():
            raise Cancelled("cancelled during sweep")
        p2 = proc.model_copy(update={"temperature_K": float(Tset), "initial_temperature_K": None})
        tm = StackThermalModel(mesh, dom, p2, phys)
        T = tm.solve(np.full(len(mesh.nodes), float(Tset)), None, ss.picard_tol, ss.picard_max_iter).T
        Twaf, Tedge = samp.wafer_T(T), samp.edge_fun(T)
        for i, P in enumerate(Ps):
            ctx = _make_ctx(cfg, dom, film, tm, p2)
            q = qs_solve(ctx, Twaf, Tedge, float(P))
            th = q["G_front"] * 1e9 * proc.deposition_time_s       # linear-in-time accumulation at steady state
            cv_total[i, j] = uniformity.total_cv(rc, th, dom.wafer_radius)
            mid = dom.n_wafers // 2
            wiwnu_c[i, j] = uniformity.wafer_stats(rc, th[mid], dom.wafer_radius)["cv_pct"]
            wtwnu[i, j] = uniformity.wafer_to_wafer([_area_mean(rc, th[w], dom.wafer_radius) for w in range(dom.n_wafers)])["cv_pct"]
            rate[i, j] = np.mean([_area_mean(rc, th[w], dom.wafer_radius) for w in range(dom.n_wafers)]) / (proc.deposition_time_s / 60.0)
        hooks.progress(1.0, f"sweep {j+1}/{len(Ts)}")
    return {"T_K": Ts, "P_Pa": Ps, "cv_total_pct": cv_total, "wiwnu_center_wafer_pct": wiwnu_c, "wtwnu_pct": wtwnu,
            "rate_nm_min": rate}
