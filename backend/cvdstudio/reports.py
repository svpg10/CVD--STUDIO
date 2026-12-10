"""Report generation (HTML with embedded figures, PDF, Markdown, JSON) from stored run results."""
from __future__ import annotations

import base64
import io
import json
from datetime import datetime

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402

from .results import RunResult, SOLUTION_CLASS  # noqa: E402

EQUATIONS = [
    ("Thermal", "(rho c)_eff dT/dt = (1/r) d/dr(r k_r dT/dr) + d/dz(k_z dT/dz); homogenised wafer stack; Robin radiation+conduction BC at the stack edge"),
    ("Flow", "d(p^2)/dz = -16 mu F R T / (pi B), annular Poiseuille flow, ideal gas, compressible"),
    ("Gap species", "(1/r) d/dr(r D h dC/dr) = (k_lo + k_up) C, C(R) = C_annulus"),
    ("Annulus species", "dF_p/dz = -s(z) F_p / Q(z), plug flow, hot-wall deposition included"),
    ("Kinetics", "k_s = A exp(-Ea/RT) (first order); growth rate G = k_s C M_f / rho_f"),
]

ASSUMPTIONS = [
    "Reduced-order axisymmetric model - not full 3D CFD; no azimuthal variation.",
    "Heater zones are ideal wall-temperature setpoints (no heater power / controller dynamics).",
    "Wafer stack homogenised for heat conduction; effective radiation between wafers linearised.",
    "Continuum gas, laminar annular flow, no bulk flow inside wafer gaps, boat rods/injector not in the flow path.",
    "First-order irreversible surface reaction; no H2 inhibition; heat of reaction neglected.",
    "Rate constants are calibration defaults unless the user supplies measured values.",
]


def _png(fig) -> bytes:
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=130, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    return buf.getvalue()


def make_figures(res: RunResult) -> dict[str, plt.Figure]:
    a, n = res.a, res.n
    figs: dict[str, plt.Figure] = {}
    rc = a["rc"] * 1e3
    # radial thickness profiles
    fig, ax = plt.subplots(figsize=(6, 3.4))
    sel = sorted({1, max(1, n // 2), n})
    for w in sel:
        ax.plot(np.concatenate([-rc[::-1], rc]), np.concatenate([a["thick_front_m"][w - 1][::-1], a["thick_front_m"][w - 1]]) * 1e9, label=f"Wafer {w}")
    ax.set(xlabel="Radius (mm)", ylabel="Thickness (nm)", title="Radial thickness profile (front face)")
    ax.legend(); ax.grid(alpha=0.3)
    figs["radial"] = fig
    # growth
    fig, ax = plt.subplots(figsize=(6, 3.4))
    ax.plot(a["t"], (a["ts_mean_front_m"] * 1e9).mean(axis=1), lw=2, label="stack mean")
    for w in sel:
        ax.plot(a["t"], a["ts_mean_front_m"][:, w - 1] * 1e9, lw=1, alpha=0.7, label=f"wafer {w}")
    ax.set(xlabel="Time (s)", ylabel="Mean thickness (nm)", title="Film growth vs time"); ax.legend(); ax.grid(alpha=0.3)
    figs["growth"] = fig
    # wafer-to-wafer
    fig, ax = plt.subplots(figsize=(6, 3.4))
    ax.bar(range(1, n + 1), [p["front"]["mean"] for p in res.meta["per_wafer"]], color="#3b82f6")
    ax.set(xlabel="Wafer (1 = gas-inlet side)", ylabel="Mean front-face thickness (nm)", title="Wafer-to-wafer thickness"); ax.grid(alpha=0.3, axis="y")
    figs["w2w"] = fig
    # thickness map of mid wafer
    w = max(1, n // 2)
    fig, ax = plt.subplots(figsize=(4.2, 3.6), subplot_kw={"projection": "polar"})
    th = np.linspace(0, 2 * np.pi, 120)
    rr, tt = np.meshgrid(a["rc"] * 1e3, th)
    Z = np.tile(a["thick_front_m"][w - 1] * 1e9, (len(th), 1))
    m = ax.pcolormesh(tt, rr, Z, shading="auto", cmap="turbo"); ax.set_yticklabels([]); ax.set_title(f"Wafer {w} thickness (nm)")
    fig.colorbar(m, ax=ax, pad=0.1)
    figs["map"] = fig
    # temperature slice
    nodes, tris = a["mesh_nodes"], a["mesh_tris"]
    fig, ax = plt.subplots(figsize=(4.2, 3.6))
    tc = ax.tripcolor(nodes[:, 0] * 1e3, nodes[:, 1] * 1e3, tris, a["T_final"], shading="gouraud", cmap="turbo")
    ax.set(xlabel="r (mm)", ylabel="z (mm)", title="Temperature, stack domain (K)"); fig.colorbar(tc, ax=ax)
    figs["temp"] = fig
    # convergence
    fig, ax = plt.subplots(figsize=(6, 3.4))
    for key, lab in (("conv_energy", "Energy (Picard)"), ("conv_coupling", "Flow/species coupling")):
        arr = a[key]
        if len(arr):
            ax.semilogy(np.arange(len(arr)), np.maximum(arr[:, 2], 1e-18), label=lab)
    ax.set(xlabel="Cumulative iteration", ylabel="Residual", title="Solver convergence"); ax.legend(); ax.grid(alpha=0.3, which="both")
    figs["conv"] = fig
    if "sweep_cv_total_pct" in a:
        fig, ax = plt.subplots(figsize=(5, 3.8))
        c = ax.contourf(a["sweep_T_K"], a["sweep_P_Pa"], a["sweep_cv_total_pct"], 20, cmap="turbo")
        fig.colorbar(c, ax=ax, label="CV (%)"); ax.set(xlabel="Temperature (K)", ylabel="Pressure (Pa)", title="Parameter sweep: uniformity CV")
        figs["sweep"] = fig
    return figs


def _tables(res: RunResult, cfg: dict) -> dict[str, list[list[str]]]:
    s = res.meta["summary"]
    d = res.meta["diagnostics"]
    return {
        "Results summary": [["Mean thickness", f"{s['mean_thickness_nm']:.1f} nm"], ["Uniformity (total CV)", f"{s['uniformity_cv_pct']:.2f} %"],
                            ["Mean WIWNU (CV)", f"{s['wiwnu_cv_mean_pct']:.2f} %"], ["WTWNU (CV)", f"{s['wtwnu_cv_pct']:.2f} %"],
                            ["Deposition rate", f"{s['deposition_rate_nm_min']:.2f} nm/min"], ["Precursor depletion", f"{s['precursor_depletion_pct']:.1f} %"],
                            ["Process time", f"{s['simulation_time_s']:.0f} s"]],
        "Process": [[k, str(v)] for k, v in cfg["process"].items() if v not in (None, [])],
        "Geometry": [[k, str(v)] for k, v in cfg["reactor"].items()],
        "Diagnostics": [["Mass balance rel. error", f"{d['mass_balance']['relative_error']:.2e}"],
                        ["Knudsen (gap)", f"{d['flow']['knudsen_gap']:.2e}"], ["Reynolds", f"{d['flow']['reynolds']:.3f}"],
                        ["Mean velocity", f"{d['flow']['mean_velocity_m_s']:.4f} m/s"], ["Gap flux balance err", f"{d['gap_balance_err']:.2e}"]],
        "Per wafer": [["Wafer", "Mean (nm)", "WIWNU CV (%)", "T mean (K)"]] + [
            [str(p["index"]), f"{p['front']['mean']:.1f}", f"{p['front']['cv_pct']:.2f}", f"{p['T_mean_K']:.1f}"] for p in res.meta["per_wafer"]],
    }


def build_report(res: RunResult, project_name: str, fmt: str = "html") -> tuple[bytes, str, str]:
    cfg = json.loads((res.dir / "config.json").read_text())
    tabs = _tables(res, cfg)
    figs = make_figures(res)
    warns = res.meta["meta"]["warnings"]
    film = res.meta["meta"]["film"]
    stamp = datetime.now().strftime("%Y-%m-%d %H:%M")
    if fmt == "json":
        return json.dumps({"project": project_name, "generated": stamp, "summary": res.meta["summary"], "per_wafer": res.meta["per_wafer"],
                           "diagnostics": res.meta["diagnostics"], "warnings": warns, "config": cfg}, indent=1).encode(), "application/json", "json"
    if fmt == "md":
        lines = [f"# CVD Studio report - {project_name}", f"_generated {stamp} · CVD Studio, made by Venkat Pranav, Santhosh and Sachin_", "", f"**Solution class:** {SOLUTION_CLASS}", ""]
        for t, rows in tabs.items():
            lines += [f"## {t}", ""]
            for r in rows:
                lines.append("| " + " | ".join(r) + " |")
                if r is rows[0] and t == "Per wafer":
                    lines.append("|" + "---|" * len(r))
            lines.append("")
        lines += ["## Governing equations"] + [f"- **{k}:** {v}" for k, v in EQUATIONS] + ["", "## Assumptions"] + [f"- {x}" for x in ASSUMPTIONS]
        lines += ["", "## Kinetics provenance", f"- {film['kinetics_source']} (confidence: {film['kinetics_confidence']})", f"- Limitations: {film['limitations']}"]
        if warns:
            lines += ["", "## Warnings"] + [f"- {w}" for w in warns]
        return "\n".join(lines).encode(), "text/markdown", "md"
    if fmt == "pdf":
        from matplotlib.backends.backend_pdf import PdfPages
        buf = io.BytesIO()
        with PdfPages(buf) as pdf:
            fig = plt.figure(figsize=(8.27, 11.69)); fig.text(0.07, 0.95, f"CVD Studio report - {project_name}", fontsize=16, weight="bold")
            fig.text(0.07, 0.925, f"generated {stamp} · CVD Studio, made by Venkat Pranav, Santhosh and Sachin", fontsize=8)
            y = 0.89
            fig.text(0.07, y, "Solution class: " + SOLUTION_CLASS, fontsize=7, wrap=True); y -= 0.04
            for t in ("Results summary", "Diagnostics"):
                fig.text(0.07, y, t, fontsize=10, weight="bold"); y -= 0.02
                for r in tabs[t]:
                    fig.text(0.09, y, f"{r[0]}", fontsize=8); fig.text(0.45, y, f"{r[1]}", fontsize=8); y -= 0.017
                y -= 0.015
            fig.text(0.07, y, "Assumptions", fontsize=10, weight="bold"); y -= 0.02
            for x in ASSUMPTIONS:
                fig.text(0.09, y, "- " + x[:120], fontsize=7); y -= 0.015
            y -= 0.01
            fig.text(0.07, y, "Kinetics: " + film["kinetics_source"][:110], fontsize=7); y -= 0.015
            for w in warns:
                fig.text(0.07, y, "WARNING: " + w[:110], fontsize=7, color="#b45309"); y -= 0.015
            pdf.savefig(fig); plt.close(fig)
            for k, f in figs.items():
                pdf.savefig(f, bbox_inches="tight"); plt.close(f)
        return buf.getvalue(), "application/pdf", "pdf"
    # html
    imgs = {k: base64.b64encode(_png(f)).decode() for k, f in figs.items()}
    h = [f"<html><head><meta charset='utf-8'><title>CVD Studio report</title><style>body{{font:14px system-ui;margin:2rem auto;max-width:960px;color:#111}}"
         "table{border-collapse:collapse;margin:0 0 1rem}td,th{border:1px solid #ccc;padding:3px 8px;font-size:13px}h2{border-bottom:1px solid #ddd}"
         ".w{background:#fff4e0;border-left:4px solid #e08a00;padding:6px 10px;margin:4px 0}img{max-width:48%}</style></head><body>",
         f"<h1>CVD Studio report - {project_name}</h1><p>Generated {stamp}. Run <code>{res.dir.name}</code>. CVD Studio, made by Venkat Pranav, Santhosh and Sachin.</p>",
         f"<p><b>Solution class:</b> {SOLUTION_CLASS}</p>"]
    for w in warns:
        h.append(f"<div class='w'>&#9888; {w}</div>")
    for t, rows in tabs.items():
        h.append(f"<h2>{t}</h2><table>")
        for i, r in enumerate(rows):
            tag = "th" if (t == "Per wafer" and i == 0) else "td"
            h.append("<tr>" + "".join(f"<{tag}>{c}</{tag}>" for c in r) + "</tr>")
        h.append("</table>")
    h.append("<h2>Figures</h2><div>" + "".join(f"<img src='data:image/png;base64,{b}'>" for b in imgs.values()) + "</div>")
    h.append("<h2>Governing equations</h2><ul>" + "".join(f"<li><b>{k}:</b> {v}</li>" for k, v in EQUATIONS) + "</ul>")
    h.append("<h2>Assumptions and limitations</h2><ul>" + "".join(f"<li>{x}</li>" for x in ASSUMPTIONS) + "</ul>")
    h.append(f"<h2>Kinetics provenance</h2><p>{film['kinetics_source']} <i>(confidence: {film['kinetics_confidence']})</i><br>Limitations: {film['limitations']}</p>")
    h.append("</body></html>")
    return "".join(h).encode(), "text/html", "html"
