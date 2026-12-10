"""End-to-end numerical checks of the coupled solver: conservation, analytic limits, convergence, trends."""
import numpy as np
import pytest

from cvdstudio import library
from cvdstudio.kinetics import film_params
from cvdstudio.schemas import MeshSettings, PhysicsConfig, ProcessParams, ReactorSpec, SolverSettings
from cvdstudio.solver import SimConfig, run_simulation
from cvdstudio.units import R_GAS


def cfg(spec=None, **proc):
    spec = spec or library.reactor_spec("vertical_lpcvd_6")
    steps = proc.pop("n_time_steps", 8)
    ph = proc.pop("physics", PhysicsConfig())
    mesh = proc.pop("mesh", MeshSettings())
    return SimConfig(spec, ProcessParams(**proc), ph, mesh, SolverSettings(n_time_steps=steps))


@pytest.fixture(scope="module")
def base():
    return run_simulation(cfg())


def test_species_mass_balance_closes(base):
    mb = base["results"]["diagnostics"]["mass_balance"]
    assert mb["relative_error"] < 1e-5
    assert mb["consumed_mol_s"] == pytest.approx(mb["wafers_mol_s"] + mb["plates_mol_s"] + mb["wall_mol_s"], rel=1e-5)
    assert base["results"]["diagnostics"]["gap_balance_err"] < 1e-9


def test_energy_balance_in_thermal_steady_state(base):
    # steady wafer stack with no heat source: net heat through all Robin boundaries ~ 0
    q = base["results"]["diagnostics"]["thermal_boundary_heat_flow_W"]
    assert abs(sum(q.values())) < 1e-6


def test_thickness_accumulates_linearly_in_isothermal_steady_run(base):
    a = base["arrays"]
    t, m = a["t"], a["ts_mean_front_m"].mean(axis=1)
    assert m[0] == 0.0 and np.all(np.diff(m) > 0)
    assert m[len(t) // 2] / m[-1] == pytest.approx(t[len(t) // 2] / t[-1], rel=1e-6)   # linear in time


def test_dilute_limit_matches_analytic_growth_rate():
    """Negligible kinetics -> no depletion, no gap gradients: G = k_s C V_m exactly."""
    c = cfg(kinetics_A_m_s=1e3, n_time_steps=4)
    out = run_simulation(c)
    p = c.process
    film = film_params(p)
    ks = film["A"] * np.exp(-film["Ea"] / (R_GAS * p.temperature_K))
    x = p.precursor_flow_sccm / (p.precursor_flow_sccm + p.carrier_flow_sccm)
    C = x * p.pressure_Pa / (R_GAS * p.temperature_K)
    expected_nm = ks * C * film["Vm"] * p.deposition_time_s * 1e9
    got = out["results"]["summary"]["mean_thickness_nm"]
    assert got == pytest.approx(expected_nm, rel=2e-3)
    assert out["results"]["summary"]["uniformity_cv_pct"] < 0.05


def test_time_step_sensitivity_on_thermal_transient():
    """Wafers loaded cold into a hot furnace: thickness must converge as dt -> 0."""
    res = []
    for n in (6, 12, 24, 48):
        out = run_simulation(cfg(initial_temperature_K=600.0, n_time_steps=n, deposition_time_s=1800.0,
                                 physics=PhysicsConfig()))
        res.append(out["results"]["summary"]["mean_thickness_nm"])
    d = np.abs(np.diff(res))
    assert d[2] < d[1] < d[0], res
    # backward-Euler thermal stepping is first order in dt: successive differences halve
    order = np.log2(d[1] / d[2])
    assert 0.7 < order < 1.4, (order, res)
    # Richardson-extrapolated limit is within a few percent of the finest run (quantifies the dt error)
    limit = res[3] + (res[3] - res[2])
    assert abs(limit - res[3]) / limit < 0.03, res


def test_mesh_refinement_sensitivity():
    vals = []
    for base_s, edge_s in ((0.04, 0.02), (0.02, 0.008), (0.01, 0.004)):
        out = run_simulation(cfg(initial_temperature_K=600.0, n_time_steps=12, deposition_time_s=1800.0,
                                 mesh=MeshSettings(base_size_m=base_s, edge_size_m=edge_s)))
        vals.append(out["results"]["summary"]["mean_thickness_nm"])
    assert abs(vals[2] - vals[1]) <= abs(vals[1] - vals[0]) + 1e-9
    assert abs(vals[2] - vals[1]) / vals[2] < 0.01, vals


def test_arrhenius_trend_and_uniformity_physics():
    lo = run_simulation(cfg(temperature_K=780.0, n_time_steps=3))["results"]["summary"]
    hi = run_simulation(cfg(temperature_K=900.0, n_time_steps=3))["results"]["summary"]
    assert hi["deposition_rate_nm_min"] > lo["deposition_rate_nm_min"]
    # hotter -> larger Thiele modulus -> worse within-wafer and wafer-to-wafer uniformity (reaction-limited -> transport-limited)
    assert hi["wiwnu_cv_mean_pct"] > lo["wiwnu_cv_mean_pct"]
    assert hi["wtwnu_cv_pct"] > lo["wtwnu_cv_pct"]


def test_more_precursor_flow_reduces_depletion():
    a = run_simulation(cfg(precursor_flow_sccm=50.0, carrier_flow_sccm=150.0, n_time_steps=3))["results"]["summary"]
    b = run_simulation(cfg(precursor_flow_sccm=400.0, carrier_flow_sccm=1200.0, n_time_steps=3))["results"]["summary"]
    assert b["precursor_depletion_pct"] < a["precursor_depletion_pct"]
    assert b["wtwnu_cv_pct"] < a["wtwnu_cv_pct"]


def test_temperature_ramp_compensation_changes_uniformity():
    """Zone offsets are a real lever: raising the outlet-side zone reduces wafer-to-wafer non-uniformity."""
    flat = run_simulation(cfg(n_time_steps=3))["results"]["summary"]["wtwnu_cv_pct"]
    ramp = run_simulation(cfg(n_time_steps=3, zone_offsets_K=[0.0, 0.0, 12.0]))["results"]["summary"]["wtwnu_cv_pct"]
    assert ramp < flat


def test_horizontal_reactor_runs_and_conserves_mass():
    out = run_simulation(cfg(library.reactor_spec("horizontal_lpcvd_6"), n_time_steps=4,
                             precursor_flow_sccm=60.0, carrier_flow_sccm=180.0))
    assert out["results"]["diagnostics"]["mass_balance"]["relative_error"] < 1e-5
    assert out["results"]["summary"]["mean_thickness_nm"] > 0


def test_pressure_profile_monotone_and_outlet_set(base):
    a = base["arrays"]
    assert a["P"][-1] == pytest.approx(1000.0) and np.all(np.diff(a["P"]) <= 1e-12)


def test_fields_come_from_arrays_not_constants(base):
    a = base["arrays"]
    assert a["thick_front_m"].std() > 0 and a["gap_c"].min() > 0 and a["gap_c"].max() <= 1.0 + 1e-12
    assert np.all(a["conv_energy"][:, 2] >= 0) and len(a["conv_coupling"]) > 0
    # residuals actually fall below tolerance on convergence
    assert a["conv_coupling"][:, 2].min() < 1e-8


def test_sweep_is_real_model_output():
    c = cfg(n_time_steps=2)
    c.solver.run_sweep = True
    c.solver.sweep_n = 3
    out = run_simulation(c)["arrays"]
    cv = out["sweep_cv_total_pct"]
    assert cv.shape == (3, 3) and cv.std() > 0 and np.all(np.isfinite(cv))
    # the sweep point equal to the base condition matches the transient run's steady-state uniformity
    c2 = cfg(n_time_steps=2, temperature_K=out["sweep_T_K"][1], pressure_Pa=out["sweep_P_Pa"][1])
    s = run_simulation(c2)["results"]["summary"]["uniformity_cv_pct"]
    assert cv[1, 1] == pytest.approx(s, rel=1e-3)
