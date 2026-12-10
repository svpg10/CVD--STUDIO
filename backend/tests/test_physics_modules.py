"""Unit + numerical tests for gas properties, kinetics, flow, gap diffusion, uniformity, units."""
import numpy as np
import pytest
from scipy.special import i0

from cvdstudio import flow, gasprops, kinetics, species, uniformity, units
from cvdstudio.materials import FILMS


# ------------------------------------------------------------------ units
def test_unit_conversions():
    assert units.convert(1.0, "Torr", "Pa", "pressure") == pytest.approx(133.3224, rel=1e-5)
    assert units.convert(500, "nm", "mm", "length") == pytest.approx(5e-4)
    assert units.convert(10, "min", "s", "time") == 600.0
    assert units.convert_temperature(850.0, "K", "C") == pytest.approx(576.85)
    assert units.convert_temperature(25.0, "C", "K") == pytest.approx(298.15)
    # 1 sccm = 7.437e-7 mol/s ; 1 mol at 0C,1atm = 22.414 L
    assert units.sccm_to_mol_s(1.0) == pytest.approx(1e-6 / 60 / 22.414e-3 * 1.0, rel=1e-3)
    assert units.mol_s_to_sccm(units.sccm_to_mol_s(123.4)) == pytest.approx(123.4)
    with pytest.raises(ValueError):
        units.convert(1, "furlong", "m", "length")


# ------------------------------------------------------------------ gas properties vs reference data
def test_gas_properties_against_reference():
    assert gasprops.viscosity_pure("N2", 300.0) == pytest.approx(1.78e-5, rel=0.03)
    assert gasprops.conductivity_pure("N2", 300.0) == pytest.approx(0.0259, rel=0.05)
    assert gasprops.cp_molar("N2", 850.0) == pytest.approx(31.7, rel=0.01)
    assert gasprops.cp_molar("SiH4", 300.0) == pytest.approx(42.8, rel=0.02)
    # binary diffusion of SiH4 in N2 at 1 atm, 300 K ~ 0.16 cm2/s ; scales as T^1.75-ish / P
    D1 = gasprops.diffusion_binary("SiH4", "N2", 300.0, 101325.0)
    assert 0.12e-4 < D1 < 0.22e-4
    D2 = gasprops.diffusion_binary("SiH4", "N2", 300.0, 1013.25)
    assert D2 / D1 == pytest.approx(100.0, rel=1e-9)


def test_mixture_limits_and_blanc():
    m1 = gasprops.mixture(800.0, {"SiH4": 1e-9, "N2": 1.0})
    assert m1["mu"] == pytest.approx(gasprops.viscosity_pure("N2", 800.0), rel=1e-6)
    Dm = gasprops.diffusion_in_mixture("SiH4", 800.0, 1000.0, {"SiH4": 0.1, "N2": 0.9})
    assert Dm == pytest.approx(gasprops.diffusion_binary("SiH4", "N2", 800.0, 1000.0), rel=1e-12)


# ------------------------------------------------------------------ kinetics
def test_arrhenius_and_growth_rate():
    ks1 = kinetics.rate_constant(800.0, 1e6, 150e3)
    ks2 = kinetics.rate_constant(900.0, 1e6, 150e3)
    assert ks2 / ks1 == pytest.approx(np.exp(150e3 / 8.314462618 * (1 / 800 - 1 / 900)), rel=1e-9)
    Vm = FILMS["poly_si"]["M"] / FILMS["poly_si"]["rho"]
    assert Vm == pytest.approx(12.06e-6, rel=2e-3)   # cm3/mol of Si
    assert kinetics.growth_rate(1e-3, 0.01, Vm) == pytest.approx(1e-3 * 0.01 * Vm)


# ------------------------------------------------------------------ gap diffusion: analytic Bessel solution
@pytest.mark.parametrize("phi", [0.3, 1.0, 3.0, 8.0])
def test_gap_matches_bessel_solution(phi):
    R, h, D = 0.15, 0.03, 0.01
    ks_sum = phi ** 2 * D * h / R ** 2           # 2 k_s
    nr = 800
    g = species.solve_gap(R, nr, h, np.full(nr, D), np.full(nr, ks_sum))
    exact = i0(phi * g["rc"] / R) / i0(phi)
    assert np.max(np.abs(g["c"] - exact) / exact) < 2e-4
    # uptake: kappa = 2 pi R h D (phi/R) I1(phi)/I0(phi)
    from scipy.special import i1
    kappa_exact = 2 * np.pi * R * h * D * (phi / R) * i1(phi) / i0(phi)
    assert g["kappa"] == pytest.approx(kappa_exact, rel=2e-4)
    assert g["rim_flux"] == pytest.approx(g["kappa"], rel=1e-9)     # discrete mass conservation


# ------------------------------------------------------------------ flow
def test_annulus_flow_matches_closed_form():
    Ro, Ri, mu, dpdz = 0.2, 0.15, 3.5e-5, 0.8
    r = np.linspace(Ri, Ro, 4001)
    u = flow.velocity_profile(r, dpdz, mu, Ro, Ri)
    assert u[0] == pytest.approx(0.0, abs=1e-12) and u[-1] == pytest.approx(0.0, abs=1e-12)
    Q = np.trapezoid(2 * np.pi * r * u, r)
    Q_exact = np.pi * dpdz * flow.annulus_B(Ro, Ri) / (8 * mu)
    assert Q == pytest.approx(Q_exact, rel=1e-5)


def test_pressure_integration_monotone_and_outlet_bc():
    z = np.linspace(0, 0.5, 200)
    T = np.full_like(z, 850.0)
    F = np.full_like(z, 4e-4)
    mu = np.full_like(z, 3.5e-5)
    p = flow.integrate_pressure(z, T, F, mu, 1000.0, 0.2, 0.15)
    assert p[-1] == pytest.approx(1000.0)
    assert np.all(np.diff(p) <= 0)
    # compare against analytic d(p^2)/dz constant
    slope = -16 * 3.5e-5 * 4e-4 * 8.314462618 * 850.0 / (np.pi * flow.annulus_B(0.2, 0.15))
    assert (p[0] ** 2 - p[-1] ** 2) / (z[-1] - z[0]) == pytest.approx(-slope, rel=1e-9)


# ------------------------------------------------------------------ uniformity
def test_uniformity_metrics():
    r = (np.arange(400) + 0.5) * 0.15 / 400
    flat = wafer = np.full_like(r, 400.0)
    s = uniformity.wafer_stats(r, flat, 0.15)
    assert s["cv_pct"] == pytest.approx(0.0, abs=1e-12) and s["mean"] == pytest.approx(400.0)
    lin = 400.0 * (1 + 0.1 * (r / 0.15))               # +10% at the edge
    s = uniformity.wafer_stats(r, lin, 0.15)
    assert s["mean"] == pytest.approx(400.0 * (1 + 0.1 * 2 / 3), rel=1e-3)     # area-weighted mean of r
    assert s["range_pct"] == pytest.approx(100 * (lin.max() - lin.min()) / (2 * s["mean"]), rel=1e-9)
    w = uniformity.wafer_to_wafer([100.0, 110.0, 90.0])
    assert w["mean"] == pytest.approx(100.0) and w["cv_pct"] == pytest.approx(100 * np.std([100, 110, 90]) / 100)
    assert uniformity.total_cv(r, np.stack([flat, flat]), 0.15) == pytest.approx(0.0, abs=1e-12)
