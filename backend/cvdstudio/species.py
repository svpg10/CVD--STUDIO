"""Species transport + coupled flow/species quasi-steady solve.

Inter-wafer gap (axisymmetric diffusion with first-order wall reaction on both faces; no bulk flow):
    (1/r) d/dr ( r D h dC/dr ) = (k_lo(r) + k_up(r)) C ,    C(R) = C_rim ,  dC/dr(0) = 0
  solved with a conservative finite-volume scheme; the problem is linear in C_rim, so the gap is characterised by
  its uptake  kappa = 2 pi  integral r (k_lo + k_up) c(r) dr   [m3/s]   (c = C / C_rim).

Annulus (plug flow along the tube, well mixed across the annulus, axial diffusion neglected: Pe >> 1):
    dF_p/dz = - s(z) F_p / Q(z),     Q = F_tot R T / p
    s(z) = kappa_k / len_k  (slab k, wafer gap)  +  2 pi R_t k_s(T_wall) (hot-wall deposition)
    F_tot = F_c + F_p + 2 (F_p0 - F_p)   (SiH4 -> Si + 2 H2, net +1 mole of gas per mole consumed)

Flow <-> species coupling: p(z) depends on F_tot(z) and mu(x(z)), while F_p(z) depends on p(z) and the gap
uptake (D depends on p, x). The pair is closed by fixed-point iteration; the residual history is recorded.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
from scipy.integrate import solve_ivp
from scipy.linalg import solve_banded

from . import flow, gasprops
from .kinetics import rate_constant
from .units import R_GAS


# ------------------------------------------------------------------------------------- gap
def solve_gap(R: float, nr: int, h: float, D_c, ks_sum_c):
    """Finite-volume solution with C_rim = 1.

    D_c, ks_sum_c : arrays at the nr cell centres.  Returns dict(rc, c, kappa, rim_flux).
    """
    dr = R / nr
    rc = (np.arange(nr) + 0.5) * dr
    rf = np.arange(1, nr) * dr                      # interior faces
    Df = 2.0 * D_c[:-1] * D_c[1:] / (D_c[:-1] + D_c[1:])
    g = h * Df * rf / dr
    gR = h * D_c[-1] * R / (0.5 * dr)
    vol = rc * dr
    sink = ks_sum_c * vol
    diag = sink.copy()
    diag[:-1] += g
    diag[1:] += g
    diag[-1] += gR
    ab = np.zeros((3, nr))
    ab[0, 1:] = -g
    ab[1] = diag
    ab[2, :-1] = -g
    rhs = np.zeros(nr)
    rhs[-1] = gR
    c = solve_banded((1, 1), ab, rhs)
    kappa = 2.0 * np.pi * float(np.sum(sink * c))
    rim_flux = 2.0 * np.pi * gR * (1.0 - c[-1])
    return {"rc": rc, "c": c, "kappa": kappa, "rim_flux": rim_flux}


# ------------------------------------------------------------------------------------- coupled solve
@dataclass
class QSContext:
    dom: object
    proc: object
    phys: object
    film: dict
    nr: int
    Fp0: float
    Fc: float
    Tw_fun: object                 # z -> wall temperature
    coupling_tol: float = 1e-8
    coupling_max_iter: int = 30
    sub: int = 12                  # fine-grid points per slab


def _composition(F, Fp0, Fc, expansion: bool):
    X = Fp0 - F
    if expansion:
        Ft = Fc + F + 2.0 * X
        x = {"SiH4": F / Ft, "N2": Fc / Ft, "H2": 2.0 * X / Ft}
    else:
        Ft = Fc + Fp0 + 0.0 * F
        x = {"SiH4": F / Ft, "N2": 1.0 - F / Ft}
    return Ft, x


def qs_solve(ctx: QSContext, T_waf: np.ndarray, Tedge_fun, P_out: float) -> dict:
    """Quasi-steady coupled flow + species solution for given wafer temperature profiles.

    T_waf : (n_wafers, nr) wafer temperature at the cell-centre radii.
    """
    dom, film, nr = ctx.dom, ctx.film, ctx.nr
    n = dom.n_wafers
    R = dom.wafer_radius
    Ro, Ri = dom.tube_radius, dom.wafer_radius
    zw = np.array(dom.wafer_z)
    zb = np.concatenate([[dom.stack_z_lo], zw, [dom.stack_z_hi]])          # slab boundaries, n+2
    ng = n + 1
    h_gap = np.full(ng, dom.gap_height)
    h_gap[0] = h_gap[-1] = 0.5 * (dom.pitch - dom.wafer_thickness)
    zf_list = [np.linspace(zb[k], zb[k + 1], ctx.sub, endpoint=False) for k in range(ng)]
    zf = np.concatenate(zf_list + [[zb[-1]]])
    slab_of = np.concatenate([np.full(ctx.sub, k) for k in range(ng)] + [[ng - 1]])
    Tw_f = ctx.Tw_fun(zf)
    T_ann = 0.5 * (Tw_f + Tedge_fun(zf))
    expansion = ctx.phys.include_gas_expansion
    ks_wall_f = rate_constant(Tw_f, film["A"], film["Ea"]) if ctx.phys.include_wall_deposition else np.zeros_like(zf)
    wall_s_f = 2.0 * np.pi * Ro * ks_wall_f
    A_, Ea_ = film["A"], film["Ea"]

    # per-gap surface temperature profiles
    T_lo = np.empty((ng, nr))
    T_up = np.empty((ng, nr))
    for k in range(ng):
        T_lo[k] = T_waf[max(k - 1, 0)]
        T_up[k] = T_waf[min(k, n - 1)]
    ks_lo = rate_constant(T_lo, A_, Ea_)
    ks_up = rate_constant(T_up, A_, Ea_)
    T_gap = 0.5 * (T_lo + T_up)
    zc_slab = 0.5 * (zb[:-1] + zb[1:])
    slab_len = np.diff(zb)

    P_f = np.full_like(zf, P_out)
    Fp_f = np.full_like(zf, ctx.Fp0)
    coupling_hist: list[float] = []
    gap_balance_err = 0.0
    for it in range(ctx.coupling_max_iter):
        # slab-centre state from previous iterate
        Fp_c = np.interp(zc_slab, zf, Fp_f)
        P_c = np.interp(zc_slab, zf, P_f)
        _, x_c = _composition(Fp_c, ctx.Fp0, ctx.Fc, expansion)
        gaps = []
        for k in range(ng):
            xk = {sp: float(v[k]) if np.ndim(v) else float(v) for sp, v in x_c.items()}
            D = gasprops.diffusion_in_mixture("SiH4", T_gap[k], P_c[k], xk)
            gp = solve_gap(R, nr, h_gap[k], D, ks_lo[k] + ks_up[k])
            gaps.append(gp)
            gap_balance_err = max(gap_balance_err, abs(gp["rim_flux"] - gp["kappa"]) / max(gp["kappa"], 1e-300))
        kappa = np.array([g["kappa"] for g in gaps])

        Fp_new = np.empty_like(zf)
        I_gap = np.zeros(ng)
        I_wall = 0.0
        F_cur = ctx.Fp0
        for k in range(ng):
            idx = np.where(slab_of == k)[0]
            zs = zf[idx]
            kap_len = kappa[k] / slab_len[k]
            Pk, Tk, wk = P_f, T_ann, wall_s_f

            def rhs(z, y, kap_len=kap_len):
                F = max(y[0], 0.0)
                T = np.interp(z, zf, T_ann)
                P = np.interp(z, zf, P_f)
                Ft, _ = _composition(F, ctx.Fp0, ctx.Fc, expansion)
                Q = Ft * R_GAS * T / P
                w = np.interp(z, zf, wall_s_f)
                c = F / Q
                return [-(kap_len + w) * c, kap_len * c, w * c]

            z_end = zb[k + 1]
            z_eval = np.concatenate([zs, [z_end]]) if k == ng - 1 else zs
            sol = solve_ivp(rhs, (zb[k], z_end), [F_cur, 0.0, 0.0], t_eval=np.unique(np.concatenate([z_eval, [z_end]])),
                            method="LSODA", rtol=1e-10, atol=max(ctx.Fp0, 1e-30) * 1e-14)
            ys = sol.y
            # fill fine grid for this slab (end value belongs to next slab's first point)
            tz = sol.t
            for j, zz in enumerate(zs):
                Fp_new[idx[j]] = np.interp(zz, tz, ys[0])
            I_gap[k] = ys[1][-1]
            I_wall += ys[2][-1]
            F_cur = ys[0][-1]
        Fp_new[-1] = F_cur
        Ft_f, x_f = _composition(Fp_new, ctx.Fp0, ctx.Fc, expansion)
        mix = gasprops.mixture(T_ann, x_f)
        P_new = flow.integrate_pressure(zf, T_ann, Ft_f, mix["mu"], P_out, Ro, Ri)
        res = max(float(np.max(np.abs(P_new - P_f)) / P_out), float(np.max(np.abs(Fp_new - Fp_f)) / max(ctx.Fp0, 1e-300)))
        coupling_hist.append(res)
        P_f, Fp_f = P_new, Fp_new
        if res < ctx.coupling_tol:
            break

    # final consistent quantities
    Ft_f, x_f = _composition(Fp_f, ctx.Fp0, ctx.Fc, expansion)
    mix = gasprops.mixture(T_ann, x_f)
    Q_f = Ft_f * R_GAS * T_ann / P_f
    C_ann = Fp_f / Q_f
    C_eff = np.where(kappa > 0, I_gap / np.maximum(kappa, 1e-300), 0.0)
    Vm = film["Vm"]
    rc = gaps[0]["rc"]
    c_prof = np.stack([g["c"] for g in gaps])                        # (ng, nr)
    G_lo = Vm * ks_lo * c_prof * C_eff[:, None]                      # m/s on lower surface of gap k
    G_up = Vm * ks_up * c_prof * C_eff[:, None]                      # m/s on upper surface of gap k
    # wafer i: top face <- lower surface of gap i+1; bottom face <- upper surface of gap i
    G_front = G_lo[1:ng]                                             # (n, nr)  +axis face
    G_back = G_up[0:n]                                               # (n, nr)  -axis face
    # conservation diagnostics (independent quadrature in r)
    dr = R / nr
    r_ext = np.concatenate([[0.0], rc, [R]])

    def moles_rate(G):
        # mol/s = 2 pi int r G / Vm dr, trapezoid on extended grid (G extrapolated to ends)
        Gx = np.concatenate([[G[0]], G, [G[-1]]])
        return 2.0 * np.pi * np.trapezoid(r_ext * Gx, r_ext) / Vm

    mol_wafers = sum(moles_rate(G_front[i]) + moles_rate(G_back[i]) for i in range(n))
    mol_plates = moles_rate(G_lo[0]) + moles_rate(G_up[ng - 1])
    # interior gap surfaces that belong to wafers: lo of gaps 1..n-1 are wafer top faces, up of gaps 1..n-1 bottom faces;
    # wafer 0 bottom face = up of gap 0; wafer n-1 top face = lo of gap n.  Plates = lo of gap 0 and up of gap n.
    F_in, F_out = ctx.Fp0, float(Fp_f[-1])
    consumed = F_in - F_out
    mol_wall = float(I_wall)
    bal_err = abs(consumed - (mol_wafers + mol_plates + mol_wall)) / max(consumed, 1e-300)
    Ri_, Ro_ = Ri, Ro
    mid = len(zf) // 2
    diag = flow.diagnostics(float(T_ann[mid]), float(P_f[mid]), float(Ft_f[mid]), float(mix["mu"][mid]),
                            float(mix["M"][mid]), Ro_, Ri_, dom.gap_height)
    # Thiele-type modulus per gap: phi^2 = (k_lo + k_up)_mean R^2 / (D h)
    D_c = np.array([float(gasprops.diffusion_in_mixture("SiH4", T_gap[k].mean(), P_f[np.argmin(abs(zf - zc_slab[k]))],
                    {sp: float(np.interp(zc_slab[k], zf, v)) for sp, v in x_f.items()})) for k in range(ng)])
    phi = np.sqrt((ks_lo + ks_up).mean(axis=1) * R ** 2 / (D_c * h_gap))
    return {
        "zf": zf, "T_ann": T_ann, "P": P_f, "Fp": Fp_f, "Ft": Ft_f, "C_ann": C_ann, "x": x_f, "mu": mix["mu"],
        "gap_c": c_prof, "C_eff": C_eff, "kappa": kappa, "rc": rc, "G_front": G_front, "G_back": G_back,
        "G_plate_lo": G_lo[0], "G_plate_up": G_up[ng - 1], "ks_lo": ks_lo, "ks_up": ks_up,
        "coupling_hist": coupling_hist, "gap_balance_err": gap_balance_err,
        "mass_balance": {"precursor_in_mol_s": F_in, "precursor_out_mol_s": F_out, "consumed_mol_s": consumed,
                         "wafers_mol_s": float(mol_wafers), "plates_mol_s": float(mol_plates), "wall_mol_s": mol_wall,
                         "relative_error": float(bal_err)},
        "flow_diag": diag, "thiele": phi, "D_gap": D_c, "slab_bounds": zb,
    }
