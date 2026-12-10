"""SI unit handling. Everything internal to the backend is SI (m, s, K, Pa, mol, kg).

UI-facing units (nm, mm, sccm, min) are converted only at the API boundary.
"""
from __future__ import annotations

R_GAS = 8.314462618          # J/(mol K)  CODATA 2018 (exact via k_B * N_A)
K_BOLTZMANN = 1.380649e-23   # J/K        exact
SIGMA_SB = 5.670374419e-8    # W/(m2 K4)  CODATA 2018
P_STD = 101325.0             # Pa         standard atmosphere
T_STD = 273.15               # K          standard reference for sccm

_LENGTH = {"m": 1.0, "cm": 1e-2, "mm": 1e-3, "um": 1e-6, "nm": 1e-9, "in": 0.0254, "ft": 0.3048}
_PRESSURE = {"Pa": 1.0, "kPa": 1e3, "bar": 1e5, "mbar": 100.0, "Torr": 101325.0 / 760.0,
             "mTorr": 101325.0 / 760.0 / 1000.0, "atm": 101325.0}
_TIME = {"s": 1.0, "min": 60.0, "h": 3600.0, "ms": 1e-3}


def sccm_to_mol_s(sccm: float) -> float:
    """Standard cm3/min (0 degC, 1 atm reference) -> mol/s."""
    return sccm * 1e-6 / 60.0 * P_STD / (R_GAS * T_STD)


def mol_s_to_sccm(mol_s: float) -> float:
    return mol_s * 60.0 * 1e6 * R_GAS * T_STD / P_STD


def celsius_to_kelvin(c: float) -> float:
    return c + 273.15


def kelvin_to_celsius(k: float) -> float:
    return k - 273.15


def _table(quantity: str) -> dict[str, float]:
    try:
        return {"length": _LENGTH, "pressure": _PRESSURE, "time": _TIME}[quantity]
    except KeyError as e:
        raise ValueError(f"unknown quantity '{quantity}'") from e


def convert(value: float, src: str, dst: str, quantity: str) -> float:
    """Convert between units of a linear quantity ('length', 'pressure', 'time')."""
    t = _table(quantity)
    if src not in t or dst not in t:
        raise ValueError(f"unsupported {quantity} unit: {src!r} -> {dst!r}")
    return value * t[src] / t[dst]


def convert_temperature(value: float, src: str, dst: str) -> float:
    to_k = {"K": lambda v: v, "C": lambda v: v + 273.15, "F": lambda v: (v - 32.0) * 5.0 / 9.0 + 273.15}
    from_k = {"K": lambda v: v, "C": lambda v: v - 273.15, "F": lambda v: (v - 273.15) * 9.0 / 5.0 + 32.0}
    if src not in to_k or dst not in from_k:
        raise ValueError(f"unsupported temperature unit: {src!r} -> {dst!r}")
    return from_k[dst](to_k[src](value))
