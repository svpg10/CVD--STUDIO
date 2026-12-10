"""Result store + post-processing: every field/plot payload is derived from the solver's arrays.

Fields (selectable in the viewport): temperature, film_thickness, pressure, velocity, concentration,
deposition_rate, mesh_quality.  Each payload carries unit, actual min/max, and the solution class.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from . import flow
from .units import R_GAS

SOLUTION_CLASS = ("Reduced-order axisymmetric solution (2D (r,z) FEM thermal + 1D flow + diffusion-reaction species). "
                  "Not full 3D CFD. 3D views revolve axisymmetric data.")

FIELD_META = {
    "temperature": ("Temperature", "K"),
    "film_thickness": ("Film Thickness", "nm"),
    "pressure": ("Pressure", "Pa"),
    "velocity": ("Gas Velocity", "m/s"),
    "concentration": ("Precursor Concentration", "mol/m³"),
    "deposition_rate": ("Deposition Rate", "nm/min"),
    "mesh_quality": ("Mesh Quality", "-"),
}


def clean(o):
    """JSON-safe copy: NaN / inf -> None (e.g. uniformity of a fully starved wafer is undefined)."""
    if isinstance(o, dict):
        return {k: clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [clean(v) for v in o]
    if isinstance(o, (float, np.floating)):
        return float(o) if np.isfinite(o) else None
    return o


class RunResult:
    def __init__(self, run_dir: Path):
        self.dir = Path(run_dir)
        self.meta = json.loads((self.dir / "results.json").read_text())
        z = np.load(self.dir / "arrays.npz", allow_pickle=False)
        self.a = {k: z[k] for k in z.files}
        self.n = self.meta["meta"]["n_wafers"]
        self.R = float(self.a["rc"][-1] + (self.a["rc"][1] - self.a["rc"][0]) / 2)

    # ------------------------------------------------------------------ helpers
    @staticmethod
    def _mm(x):
        return (np.asarray(x) * 1e3).tolist()

    def time_index(self, t_index: int | None) -> int:
        nt = len(self.a["t"])
        if t_index is None or t_index < 0 or t_index >= nt:
            return nt - 1
        return int(t_index)

    def thickness_at(self, ti: int):
        """Exact radial thickness [nm] at the stored step nearest to time index ``ti`` (history stored every
        ceil(N/100) steps and at the final step). Returns (front, back, step_used)."""
        idx = self.a["hist_idx"]
        j = int(np.argmin(np.abs(idx - ti)))
        if j == len(idx) - 1:   # final state: full float64 arrays (single source of truth for plots and fields)
            return self.a["thick_front_m"] * 1e9, self.a["thick_back_m"] * 1e9, int(idx[j])
        return self.a["hist_front_m"][j].astype(float) * 1e9, self.a["hist_back_m"][j].astype(float) * 1e9, int(idx[j])

    # ------------------------------------------------------------------ fields
    def field(self, name: str, t_index: int | None = None) -> dict:
        if name not in FIELD_META:
            raise KeyError(name)
        label, unit = FIELD_META[name]
        a = self.a
        ti = self.time_index(t_index)
        out = {"name": name, "label": label, "unit": unit, "solution_class": SOLUTION_CLASS,
               "time_s": float(a["t"][ti]), "time_index": ti, "n_times": int(len(a["t"]))}
        if name == "temperature":
            steps = a["snap_steps"].tolist()
            si = int(np.argmin(np.abs(np.array(steps) - ti)))
            Tn = a["snap_T"][si]
            out.update({
                "representation": "solved: 2D axisymmetric (r,z) FEM field in the wafer-stack domain; "
                                  "tube wall / heater values are the prescribed setpoint profile (boundary condition)",
                "snapshot_step": steps[si], "min": float(Tn.min()), "max": float(Tn.max()),
                "mesh": {"nodes": a["mesh_nodes"].tolist(), "tris": a["mesh_tris"].tolist()},
                "values": Tn.tolist(),
                "wall_profile": {"z": a["z"].tolist(), "T": self._wall_T(a).tolist()},
                "annulus_profile": {"z": a["z"].tolist(), "T": a["T_ann"].tolist()},
                "wafer_T_final": a["T_waf_final"].tolist(), "rc": a["rc"].tolist(),
            })
            from .solver import _tri_interp
            from .meshing import Mesh2D
            nodes = a["mesh_nodes"]
            rg = np.linspace(0, nodes[:, 0].max() * (1 - 1e-9), 60)
            zg = np.linspace(nodes[:, 1].min(), nodes[:, 1].max(), 120)
            RR, ZZ = np.meshgrid(rg, zg)
            grid = np.ma.filled(_tri_interp(Mesh2D(nodes, a["mesh_tris"]), Tn)(RR, ZZ), np.nan)
            out["grid"] = {"r_mm": self._mm(rg), "z_mm": self._mm(zg), "T": grid.tolist()}
            wall = self._wall_T(a)
            zfull = np.linspace(0.0, self._tube_length(), 240)
            out["wall_full"] = {"z_mm": self._mm(zfull), "T": self._wall_T_at(zfull).tolist(),
                                "note": "prescribed heater-zone setpoint profile (boundary condition, not solved)"}
            out["min_all"] = float(min(Tn.min(), wall.min())); out["max_all"] = float(max(Tn.max(), wall.max()))
        elif name in ("film_thickness", "deposition_rate"):
            if name == "film_thickness":
                f, b, step_used = self.thickness_at(ti)
                exact = step_used == ti
            else:
                f, b, exact = a["G_front"] * 6e10, a["G_back"] * 6e10, True   # m/s -> nm/min
            out.update({"representation": "wafer-surface field, axisymmetric (no azimuthal variation), front = +axis face",
                        "exact_at_time": bool(exact), "step_used": int(ti if name != "film_thickness" else step_used), "rc_mm": self._mm(a["rc"]), "front": f.tolist(), "back": b.tolist(),
                        "min": float(min(f.min(), b.min())), "max": float(max(f.max(), b.max()))})
        elif name == "pressure":
            out.update({"representation": "1D axial profile in the annulus (radially uniform, uniform across wafer gaps)",
                        "z_mm": self._mm(a["z"]), "values": a["P"].tolist(), "min": float(a["P"].min()), "max": float(a["P"].max())})
        elif name == "concentration":
            C_gap = a["gap_c"] * a["C_eff"][:, None]
            out.update({"representation": "annulus: 1D axial C(z); wafer gaps: radial C(r) per gap (diffusion-reaction)",
                        "z_mm": self._mm(a["z"]), "annulus": a["C_ann"].tolist(), "rc_mm": self._mm(a["rc"]),
                        "gap": C_gap.tolist(), "slab_bounds_mm": self._mm(a["slab_bounds"]),
                        "min": float(min(a["C_ann"].min(), C_gap.min())), "max": float(max(a["C_ann"].max(), C_gap.max()))})
        elif name == "velocity":
            Ro, Ri = self._radii()
            z = a["z"]
            idx = np.linspace(0, len(z) - 1, min(80, len(z))).astype(int)
            r = np.linspace(Ri, Ro, 24)
            P, T, Ft, mu = a["P"], a["T_ann"], a["Ft"], a["mu"]
            dpdz_neg = -np.gradient(P, z)
            U = np.stack([flow.velocity_profile(r[1:-1], max(dpdz_neg[i], 0.0), mu[i], Ro, Ri) for i in idx])
            U = np.concatenate([np.zeros((len(idx), 1)), U, np.zeros((len(idx), 1))], axis=1)
            out.update({"representation": "annular Poiseuille profile u(r) at each z (reduced-order, no flow inside wafer gaps)",
                        "z_mm": self._mm(z[idx]), "r_mm": self._mm(r), "values": U.tolist(),
                        "min": 0.0, "max": float(U.max())})
        elif name == "mesh_quality":
            q = a["mesh_quality"]
            out.update({"representation": "per-element quality of the 2D axisymmetric thermal mesh",
                        "mesh": {"nodes": a["mesh_nodes"].tolist(), "tris": a["mesh_tris"].tolist()},
                        "values": q.tolist(), "min": float(q.min()), "max": float(q.max()),
                        "stats": self.meta["meta"]["mesh"]})
        return clean(out)

    def _radii(self):
        # tube radius / wafer radius recovered from stored config
        cfg = json.loads((self.dir / "config.json").read_text())["reactor"] if (self.dir / "config.json").exists() else None
        if cfg:
            return cfg["tube_inner_radius_m"], 0.5 * cfg["wafer_diameter_m"]
        return self.R * 1.33, self.R

    def _tube_length(self) -> float:
        return float(json.loads((self.dir / "config.json").read_text())["reactor"]["tube_length_m"])

    def _wall_T(self, a):
        return self._wall_T_at(a["z"])

    def _wall_T_at(self, zarr):
        cfg = json.loads((self.dir / "config.json").read_text())
        from .schemas import PhysicsConfig, ProcessParams, ReactorSpec
        from .geometry import solver_domain
        from .thermal import wall_temperature
        rs, pr, ph = ReactorSpec(**cfg["reactor"]), ProcessParams(**cfg["process"]), PhysicsConfig(**cfg["physics"])
        dom = solver_domain(rs)
        zs = [pr.temperature_K + (pr.zone_offsets_K[k] if k < len(pr.zone_offsets_K) else 0.0) for k in range(len(dom.zone_edges) - 1)]
        return wall_temperature(np.asarray(zarr), dom.zone_edges, zs, ph.zone_blend_m, ph.flange_temperature_K, ph.end_decay_m)

    # ------------------------------------------------------------------ plots
    def plots(self, wafers: list[int] | None = None, face: str = "front") -> dict:
        a = self.a
        n = self.n
        wafers = wafers or sorted({1, max(1, n // 2), n})
        f, b = a["thick_front_m"] * 1e9, a["thick_back_m"] * 1e9
        face_arr = f if face == "front" else b
        rc_mm = a["rc"] * 1e3
        rr = np.concatenate([-rc_mm[::-1], rc_mm])
        radial = {f"wafer_{w}": {"r_mm": rc_mm.tolist(), "r_sym_mm": rr.tolist(),
                                  "thickness_nm": face_arr[w - 1].tolist(),
                                  "thickness_sym_nm": np.concatenate([face_arr[w - 1][::-1], face_arr[w - 1]]).tolist()}
                  for w in wafers if 1 <= w <= n}
        mf = a["ts_mean_front_m"] * 1e9
        growth = {"t_s": a["t"].tolist(), "stack_mean_nm": mf.mean(axis=1).tolist(),
                  "per_wafer_nm": {f"wafer_{i+1}": mf[:, i].tolist() for i in range(n)},
                  "center_nm": (a["ts_center_front_m"] * 1e9).tolist(), "T_wafer_mean_K": a["ts_T_wafer_mean"].tolist()}
        conv = {"energy_picard": a["conv_energy"].tolist(), "flow_species_coupling": a["conv_coupling"].tolist(),
                "gap_flux_balance": self.meta["diagnostics"]["gap_balance_err"],
                "mass_balance_rel_error": self.meta["diagnostics"]["mass_balance"]["relative_error"],
                "note": "residual histories are the actual iteration residuals of the solver (outer index = time step)"}
        sweep = None
        if "sweep_T_K" in a:
            sweep = {"T_K": a["sweep_T_K"].tolist(), "P_Pa": a["sweep_P_Pa"].tolist(),
                     "cv_total_pct": a["sweep_cv_total_pct"].tolist(), "wiwnu_center_wafer_pct": a["sweep_wiwnu_center_wafer_pct"].tolist(),
                     "wtwnu_pct": a["sweep_wtwnu_pct"].tolist(), "rate_nm_min": a["sweep_rate_nm_min"].tolist()}
        wafer_maps = {f"wafer_{w}": {"r_mm": rc_mm.tolist(), "front_nm": f[w - 1].tolist(), "back_nm": b[w - 1].tolist(),
                                      "stats_front": self.meta["per_wafer"][w - 1]["front"], "stats_back": self.meta["per_wafer"][w - 1]["back"]}
                      for w in range(1, n + 1)}
        return clean({"radial": radial, "growth": growth, "convergence": conv, "sweep": sweep, "wafers": wafer_maps,
                "wafer_to_wafer": {"index": list(range(1, n + 1)), "mean_front_nm": [p["front"]["mean"] for p in self.meta["per_wafer"]],
                                   "mean_back_nm": [p["back"]["mean"] for p in self.meta["per_wafer"]]},
                "temperature_slice_available": True, "summary": self.meta["summary"]})

    # ------------------------------------------------------------------ probe
    def probe(self, r_m: float, z_m: float, t_index: int | None = None) -> dict:
        a = self.a
        ti = self.time_index(t_index)
        from .solver import _tri_interp
        from .meshing import Mesh2D
        mesh = Mesh2D(a["mesh_nodes"], a["mesh_tris"])
        steps = a["snap_steps"].tolist()
        si = int(np.argmin(np.abs(np.array(steps) - ti)))
        Tn = a["snap_T"][si]
        Ro, Ri = self._radii()
        out = {"position_mm": [r_m * 1e3, z_m * 1e3], "time_s": float(a["t"][ti]), "sources": {}}
        zlo, zhi = a["z"][0], a["z"][-1]
        zc = float(np.clip(z_m, zlo, zhi))
        if r_m <= Ri * (1 - 1e-9) and zlo <= z_m <= zhi:
            val = _tri_interp(mesh, Tn)(np.array([r_m]), np.array([z_m]))
            out["temperature_K"] = float(val[0]) if not np.ma.is_masked(val[0]) else None
            out["sources"]["temperature_K"] = "FEM field (stack domain)"
        else:
            out["temperature_K"] = float(np.interp(zc, a["z"], a["T_ann"]))
            out["sources"]["temperature_K"] = "annulus mean gas temperature (wall/edge average)"
        out["pressure_Pa"] = float(np.interp(zc, a["z"], a["P"]))
        out["sources"]["pressure_Pa"] = "1D axial pressure profile"
        # nearest gap / wafer
        zb = a["slab_bounds"]
        k = int(np.clip(np.searchsorted(zb, z_m, side="right") - 1, 0, len(zb) - 2))
        if r_m <= Ri:
            c = float(np.interp(r_m, a["rc"], a["gap_c"][k]) * a["C_eff"][k])
            out["sources"]["concentration"] = f"gap {k} radial diffusion-reaction solution"
        else:
            c = float(np.interp(zc, a["z"], a["C_ann"]))
            out["sources"]["concentration"] = "annulus axial profile"
        out["concentration_mol_m3"] = c
        wi = int(np.argmin(np.abs(np.array(self.meta["per_wafer"] and [p["z_m"] for p in self.meta["per_wafer"]]) - z_m)))
        rr = min(r_m, Ri)
        out["nearest_wafer"] = wi + 1
        out["film_thickness_nm"] = float(np.interp(rr, a["rc"], self.thickness_at(ti)[0][wi]))
        out["deposition_rate_nm_min"] = float(np.interp(rr, a["rc"], a["G_front"][wi]) * 6e10)
        out["sources"]["film_thickness_nm"] = "front face of nearest wafer (axisymmetric)"
        return out


def list_fields() -> list[dict]:
    return [{"name": k, "label": v[0], "unit": v[1]} for k, v in FIELD_META.items()]
