"""Surface reaction kinetics and deposition rate.

Reaction:  SiH4(g) -> Si(s) + 2 H2(g)  (irreversible, first order in the near-surface precursor concentration)

    k_s = A exp(-Ea / (R T))          [m/s]
    N   = k_s C                       [mol/(m2 s)]   surface consumption flux
    G   = N * V_m,  V_m = M_f / rho_f [m/s]          film growth rate
    d(thickness)/dt = G
Assumptions: surface-reaction-limited with transport handled by the species module (diffusion in the
inter-wafer gap), no H2 inhibition or surface-coverage saturation (see ``materials.FILMS[...]['limitations']``).
"""
from __future__ import annotations

import numpy as np

from .materials import FILMS
from .units import R_GAS


def film_params(process) -> dict:
    f = dict(FILMS[process.film_id])
    if process.kinetics_A_m_s is not None:
        f["A"] = process.kinetics_A_m_s
        f["kinetics_confidence"] = "user"
    if process.kinetics_Ea_J_mol is not None:
        f["Ea"] = process.kinetics_Ea_J_mol
        f["kinetics_confidence"] = "user"
    f["Vm"] = f["M"] / f["rho"]
    return f


def rate_constant(T, A: float, Ea: float):
    return A * np.exp(-Ea / (R_GAS * np.asarray(T, dtype=float)))


def surface_flux(ks, C):
    """mol / (m2 s)"""
    return ks * C


def growth_rate(ks, C, Vm: float):
    """m/s"""
    return ks * C * Vm
