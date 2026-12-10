"""Material / gas / film database.

Every constant carries a ``source`` and a ``confidence`` tag:
  high        - standard reference data (tables, NIST, textbook)
  medium      - standard reference with larger uncertainty or approximate transcription
  typical     - handbook "typical" value; actual product / grade varies
  calibration - NOT a measured constant. A user-calibratable default that must be
                fitted to the user's own tool before quantitative use.
``used_by_solver`` states whether the reduced-order solver actually consumes the value.
"""
from __future__ import annotations

import numpy as np

# ---------------------------------------------------------------------------- gases
# Lennard-Jones parameters: sigma [Angstrom], eps/k [K]. Molar mass [kg/mol].
GASES: dict[str, dict] = {
    "N2": {
        "name": "Nitrogen", "M": 28.0134e-3, "sigma": 3.798, "eps_k": 71.4,
        "source": "LJ: Bird-Stewart-Lightfoot Table E.1; cp: NIST Shomate 500-2000 K", "confidence": "high",
    },
    "H2": {
        "name": "Hydrogen", "M": 2.01588e-3, "sigma": 2.827, "eps_k": 59.7,
        "source": "LJ: Bird-Stewart-Lightfoot Table E.1; cp: NIST Shomate 298-1000 K", "confidence": "high",
    },
    "SiH4": {
        "name": "Silane", "M": 32.1173e-3, "sigma": 4.084, "eps_k": 207.6,
        "source": "LJ: Bird-Stewart-Lightfoot Table E.1; cp: rigid-rotor + harmonic vibrations "
                  "(nu = 2187(x1), 970(x2), 2189(x3), 914(x3) cm-1)",
        "confidence": "medium",
    },
}

# Shomate coefficients (NIST WebBook), cp [J/mol/K] = A + B t + C t^2 + D t^3 + E / t^2, t = T/1000
SHOMATE = {
    "N2": (19.50583, 19.88705, -8.598535, 1.369784, 0.527601),   # 500-2000 K
    "H2": (33.066178, -11.363417, 11.432816, -2.772874, -0.158558),  # 298-1000 K
}
# SiH4 vibrational modes (wavenumber cm-1, degeneracy)
SIH4_VIB = [(2187.0, 1), (970.0, 2), (2189.0, 3), (914.0, 3)]


# ---------------------------------------------------------------------------- solids
_SI_T = np.array([300, 400, 600, 800, 1000, 1200], dtype=float)
_SI_K = np.array([148.0, 98.9, 61.9, 42.2, 31.2, 25.7])       # W/m/K  (Incropera Table A.1)
_SI_CP = np.array([712.0, 790.0, 867.0, 913.0, 946.0, 967.0])  # J/kg/K (Incropera Table A.1)


def silicon_k(T):
    return np.interp(T, _SI_T, _SI_K)


def silicon_cp(T):
    return np.interp(T, _SI_T, _SI_CP)


SOLIDS: dict[str, dict] = {
    "silicon": {"name": "Silicon (wafer)", "rho": 2330.0, "emissivity": 0.6, "color": "#6f7782",
                "k_note": "tabulated k(T), cp(T)", "source": "Incropera Table A.1; emissivity typical (T-dependent, doping dependent)",
                "confidence": "high", "used_by_solver": True},
    "quartz": {"name": "Fused quartz", "rho": 2200.0, "k": 1.4, "cp": 1000.0, "emissivity": 0.9, "color": "#9fd8e8",
               "source": "handbook typical", "confidence": "typical", "used_by_solver": False},
    "stainless_316": {"name": "Stainless steel 316", "rho": 8000.0, "k": 16.3, "cp": 500.0, "emissivity": 0.35,
                      "color": "#8c9199", "source": "handbook typical (300 K)", "confidence": "typical", "used_by_solver": False},
    "ceramic_fiber": {"name": "Ceramic fibre insulation", "rho": 200.0, "k": 0.2, "cp": 1000.0, "emissivity": 0.8,
                      "color": "#c9b79c", "source": "handbook typical (varies strongly with grade)", "confidence": "typical",
                      "used_by_solver": False},
    "fecral": {"name": "FeCrAl heater element", "rho": 7100.0, "k": 11.0, "cp": 460.0, "emissivity": 0.7, "color": "#d9733a",
               "source": "handbook typical", "confidence": "typical", "used_by_solver": False},
    "alumina": {"name": "Alumina", "rho": 3900.0, "k": 25.0, "cp": 880.0, "emissivity": 0.7, "color": "#e8e3d6",
                "source": "handbook typical", "confidence": "typical", "used_by_solver": False},
    "gas": {"name": "Process gas (fluid domain)", "color": "#4aa3ff", "source": "see gas module", "confidence": "high",
            "used_by_solver": True},
    "boundary": {"name": "Boundary region", "color": "#f2b84b", "source": "n/a", "confidence": "high", "used_by_solver": False},
}

# ---------------------------------------------------------------------------- films
# A, Ea define a first-order irreversible surface reaction rate constant k_s = A exp(-Ea / R T) [m/s].
FILMS: dict[str, dict] = {
    "poly_si": {
        "name": "Poly-silicon (SiH4 -> Si + 2 H2)", "precursor": "SiH4", "M": 28.0855e-3, "rho": 2329.0,
        "stoich_gas_per_precursor": 1.0,    # net extra gas moles per mole SiH4 consumed (1 SiH4 -> 2 H2)
        "A": 3.2e6, "Ea": 154.0e3, "order": 1,
        "kinetics_source": "Ea ~1.6 eV: typical literature LPCVD poly-Si activation energy. "
                           "A is a CALIBRATION default (set to give ~10 nm/min at 898 K, ~30 Pa SiH4); fit to your tool.",
        "kinetics_confidence": "calibration",
        "limitations": "First-order in SiH4. Real silane kinetics saturate and are inhibited by H2; "
                       "valid only at low partial pressure unless recalibrated.",
    },
    "sio2_custom": {
        "name": "SiO2 (user kinetics required)", "precursor": "SiH4", "M": 60.0843e-3, "rho": 2200.0,
        "stoich_gas_per_precursor": 1.0,
        "A": 3.2e6, "Ea": 154.0e3, "order": 1,
        "kinetics_source": "PLACEHOLDER copy of poly-Si kinetics. No validated SiH4+O2 kinetics are shipped; "
                           "film density/molar mass are real, rate constants are not. Calibrate before use.",
        "kinetics_confidence": "calibration",
        "limitations": "Oxidant transport not modelled (single precursor).",
    },
}


def list_database() -> dict:
    return {"gases": GASES, "solids": SOLIDS, "films": FILMS}
