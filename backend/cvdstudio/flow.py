"""Fluid-flow module (reduced-order, NOT 3D CFD).

Model: fully developed, laminar, axisymmetric compressible flow in the annulus between the wafer edge
(radius R_i) and the tube wall (radius R_o), driven axially. Wafer gaps carry no bulk flow (diffusion only;
justified by uniform pressure across the gap, see species module).

Equations
  Annular Poiseuille volumetric flow:  Q = pi (-dp/dz) B / (8 mu),   B = Ro^4 - Ri^4 - (Ro^2 - Ri^2)^2 / ln(Ro/Ri)
  Ideal gas + molar flow F:            Q = F R T / p
  =>  d(p^2)/dz = -16 mu F R T / (pi B)       (integrated from the outlet where p = p_set)
  Velocity profile:  u(r) = (-dp/dz)/(4 mu) [ (Ro^2 - r^2) + (Ro^2 - Ri^2) ln(r/Ro) / ln(Ro/Ri) ]
Assumptions: continuum (Kn_gap < 0.01 is reported, warning otherwise), no-slip, boat rods/injector neglected in the
annulus, inlet/outlet entrance effects neglected, gravity/buoyancy neglected (valid at LPCVD pressures).
"""
from __future__ import annotations

import numpy as np

from . import gasprops
from .units import R_GAS


def annulus_B(Ro: float, Ri: float) -> float:
    return Ro ** 4 - Ri ** 4 - (Ro ** 2 - Ri ** 2) ** 2 / np.log(Ro / Ri)


def integrate_pressure(z, T, F_tot, mu, P_out: float, Ro: float, Ri: float) -> np.ndarray:
    """Pressure profile p(z) [Pa] with p(z[-1]) = P_out; flow toward +z. Arrays on grid z."""
    B = annulus_B(Ro, Ri)
    integrand = 16.0 * mu * F_tot * R_GAS * T / (np.pi * B)   # = -d(p^2)/dz
    seg = 0.5 * (integrand[1:] + integrand[:-1]) * np.diff(z)
    cum_from_top = np.concatenate([np.cumsum(seg[::-1])[::-1], [0.0]])
    return np.sqrt(P_out ** 2 + cum_from_top)


def velocity_profile(r, dpdz_neg: float, mu: float, Ro: float, Ri: float):
    r = np.asarray(r, dtype=float)
    return dpdz_neg / (4.0 * mu) * ((Ro ** 2 - r ** 2) + (Ro ** 2 - Ri ** 2) * np.log(r / Ro) / np.log(Ro / Ri))


def diagnostics(T: float, P: float, F_tot: float, mu: float, M: float, Ro: float, Ri: float, gap_h: float) -> dict:
    Q = F_tot * R_GAS * T / P
    area = np.pi * (Ro ** 2 - Ri ** 2)
    u = Q / area
    rho = P * M / (R_GAS * T)
    Dh = 2.0 * (Ro - Ri)
    lam = float(gasprops.mean_free_path(T, P))
    out = {
        "mean_velocity_m_s": float(u), "reynolds": float(rho * u * Dh / mu), "knudsen_gap": float(lam / gap_h),
        "knudsen_annulus": float(lam / (Ro - Ri)), "mean_free_path_m": lam,
        "residence_time_s": float(np.pi * (Ro ** 2) * 1.0 / Q) if Q > 0 else float("inf"),
        "warnings": [],
    }
    if out["knudsen_gap"] > 0.01:
        out["warnings"].append("Kn(gap) > 0.01: continuum diffusion assumption degrades (slip / transition regime)")
    if out["reynolds"] > 1000:
        out["warnings"].append("Re > 1000: laminar annular-flow assumption invalid")
    return out
