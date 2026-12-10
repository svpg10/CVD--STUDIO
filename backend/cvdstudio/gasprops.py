"""Gas property module (ideal gas, Chapman-Enskog transport, mixture rules).

Equations
  Viscosity (pure, dilute gas):  mu = 2.6693e-6 * sqrt(M[g/mol] T) / (sigma[A]^2 * Omega_mu(T*))  [Pa s]
  Omega_mu, Omega_D:              Neufeld-Janzen-Aziz correlations, T* = T / (eps/k)
  Thermal conductivity:           Eucken, k = mu (cp/M + 1.25 R/M)  [W/m/K]
  Binary diffusivity:             D_AB = 1.858e-3 T^1.5 sqrt(1/M_A + 1/M_B) / (P[atm] sigma_AB^2 Omega_D) [cm2/s]
  Mixture viscosity/conductivity: Wilke (Mason-Saxena) rule
  Diffusion in a mixture:         Blanc's law
Assumptions: ideal gas, continuum (Kn < 0.01 checked by the flow module), no pressure dependence of mu, k.
All functions accept scalars or numpy arrays (SI in, SI out).
"""
from __future__ import annotations

import numpy as np

from .materials import GASES, SHOMATE, SIH4_VIB
from .units import K_BOLTZMANN, P_STD, R_GAS


def omega_mu(Ts):
    Ts = np.asarray(Ts, dtype=float)
    return (1.16145 * Ts ** -0.14874 + 0.52487 * np.exp(-0.77320 * Ts) + 2.16178 * np.exp(-2.43787 * Ts))


def omega_D(Ts):
    Ts = np.asarray(Ts, dtype=float)
    return (1.06036 * Ts ** -0.15610 + 0.19300 * np.exp(-0.47635 * Ts)
            + 1.03587 * np.exp(-1.52996 * Ts) + 1.76474 * np.exp(-3.89411 * Ts))


def cp_molar(species: str, T):
    """Molar heat capacity at constant pressure [J/mol/K]."""
    T = np.asarray(T, dtype=float)
    if species in SHOMATE:
        A, B, C, D, E = SHOMATE[species]
        t = T / 1000.0
        return A + B * t + C * t ** 2 + D * t ** 3 + E / t ** 2
    if species == "SiH4":
        # tetrahedral rigid rotor: cv = 3R (translation + rotation) + Einstein vibrational terms; cp = cv + R
        cv = 3.0 * R_GAS * np.ones_like(T)
        for wn, g in SIH4_VIB:
            theta = 1.438777 * wn  # K  (hc/k * wavenumber[cm-1])
            x = theta / T
            cv = cv + g * R_GAS * x ** 2 * np.exp(x) / (np.exp(x) - 1.0) ** 2
        return cv + R_GAS
    raise KeyError(species)


def viscosity_pure(species: str, T):
    g = GASES[species]
    T = np.asarray(T, dtype=float)
    Ts = T / g["eps_k"]
    mu_poise = 2.6693e-5 * np.sqrt(g["M"] * 1e3 * T) / (g["sigma"] ** 2 * omega_mu(Ts))  # g/cm/s
    return mu_poise * 0.1  # Pa s


def conductivity_pure(species: str, T):
    g = GASES[species]
    mu = viscosity_pure(species, T)
    return mu * (cp_molar(species, T) + 1.25 * R_GAS) / g["M"]


def diffusion_binary(a: str, b: str, T, P):
    """Binary diffusion coefficient [m2/s]."""
    ga, gb = GASES[a], GASES[b]
    sigma = 0.5 * (ga["sigma"] + gb["sigma"])
    eps = np.sqrt(ga["eps_k"] * gb["eps_k"])
    T = np.asarray(T, dtype=float)
    Ts = T / eps
    d_cm2 = (1.858e-3 * T ** 1.5 * np.sqrt(1.0 / (ga["M"] * 1e3) + 1.0 / (gb["M"] * 1e3))
             / ((np.asarray(P, dtype=float) / P_STD) * sigma ** 2 * omega_D(Ts)))
    return d_cm2 * 1e-4


def mixture(T, x: dict[str, float | np.ndarray]) -> dict:
    """Mixture mu [Pa s], k [W/m/K], cp [J/mol/K], M [kg/mol] at temperature T and mole fractions x."""
    T = np.asarray(T, dtype=float)
    names = [n for n in x if np.any(np.asarray(x[n]) > 0)]
    xs = {n: np.asarray(x[n], dtype=float) for n in names}
    tot = sum(xs.values())
    xs = {n: v / tot for n, v in xs.items()}
    mu_i = {n: viscosity_pure(n, T) for n in names}
    k_i = {n: conductivity_pure(n, T) for n in names}
    cp_i = {n: cp_molar(n, T) for n in names}

    def wilke(xd, prop):
        out = 0.0
        for i in names:
            den = 0.0
            for j in names:
                mi, mj = GASES[i]["M"], GASES[j]["M"]
                phi = (1.0 + np.sqrt(mu_i[i] / mu_i[j]) * (mj / mi) ** 0.25) ** 2 / np.sqrt(8.0 * (1.0 + mi / mj))
                den = den + xd[j] * phi
            out = out + xd[i] * prop[i] / den
        return out

    mu = wilke(xs, mu_i)
    k = wilke(xs, k_i)
    cp = sum(xs[n] * cp_i[n] for n in names)
    M = sum(xs[n] * GASES[n]["M"] for n in names)
    return {"mu": mu, "k": k, "cp_molar": cp, "M": M, "cp_mass": cp / M}


def diffusion_in_mixture(a: str, T, P, x: dict[str, float | np.ndarray]):
    """Blanc's law: 1/D_a,m = sum_{j != a} y_j / D_aj, y_j = x_j / (1 - x_a)."""
    others = [n for n in x if n != a and np.any(np.asarray(x[n]) > 0)]
    if not others:
        raise ValueError("diffusion in a pure gas is undefined; provide at least one other species")
    s = sum(np.asarray(x[n], dtype=float) for n in others)
    inv = 0.0
    for n in others:
        inv = inv + (np.asarray(x[n], dtype=float) / s) / diffusion_binary(a, n, T, P)
    return 1.0 / inv


def mean_free_path(T, P, species="N2"):
    d = GASES[species]["sigma"] * 1e-10
    return K_BOLTZMANN * np.asarray(T, dtype=float) / (np.sqrt(2.0) * np.pi * d ** 2 * np.asarray(P, dtype=float))
