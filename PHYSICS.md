# CVD Studio – physics, assumptions, provenance

All quantities SI internally. UI converts at the boundary (K, Pa, sccm, nm).

## Model chain (per time step)
1. **Wall profile** – heater-zone setpoints (+ user offsets) blended over `zone_blend_m`, decaying to `flange_temperature_K` over `end_decay_m`.
2. **Thermal** – 2-D axisymmetric FEM (P1 Galerkin, Gmsh triangles) on the homogenised wafer stack:
   `(ρc)_eff ∂T/∂t = (1/r)∂r(r k_r ∂r T) + ∂z(k_z ∂z T)`; k_r = silicon k(T) area fraction, k_z includes a linearised wafer-to-wafer radiation gap term
   (ε_wafer, Stefan–Boltzmann). Robin condition at the stack edge (radiation to wall + gas conduction); Picard iteration on k(T); backward Euler in time.
3. **Gas properties** – Chapman–Enskog viscosity/conductivity (Eucken), Neufeld collision integrals, Wilke mixing, Blanc diffusion; Shomate c_p.
4. **Flow** – compressible annular Poiseuille: `d(p²)/dz = −16 μ F R T /(π B)`; coupled to species through the SiH₄ → Si + 2 H₂ mole expansion.
5. **Species** – each wafer gap: `(1/r) d/dr(r D h dC/dr) = (k_lo + k_up) C`, `C(R) = C_annulus` (finite-volume, verified against the Bessel solution);
   annulus: `dF_p/dz = −s(z) F_p / Q(z)` with gap uptake + hot-wall deposition. Fixed-point coupling pressure ↔ species until `coupling_tol`.
6. **Kinetics** – first order, `k_s = A exp(−Ea/RT)`, growth `G = k_s C M_f/ρ_f`; thickness integrated with the trapezoidal rule on the real time grid.
7. **Uniformity** – area-weighted statistics: WIWNU (per wafer face), WTWNU (between wafer means), total CV (all faces).

## Provenance and confidence
Every material/gas/film entry carries `source` and `confidence`. `GET /api/materials` and the Materials tab show them.
Calibration-grade values (marked `calibration`) are placeholders for user data; they are never presented as validated.

## What the visualisation shows
| Field | Source | Notes |
|---|---|---|
| Temperature | FEM (stack), annulus mean T(z), wall BC | Tube/heater are *prescribed* setpoints, labelled as such |
| Film thickness / rate | per-wafer, per-face radial profiles | axisymmetric; 2-D view draws exaggerated wafer strips |
| Pressure | 1-D axial profile | uniform across r and across gaps |
| Velocity | annular Poiseuille u(r,z) | streamlines/particles are axial; particle speed is scaled for visibility |
| Concentration | annulus C(z) + gap C(r) per wafer gap | no gas value inside solid wafers |
| Mesh quality | per-element radius-ratio of the 2-D thermal mesh | |

## Known limitations
No 3-D flow, no azimuthal variation, no gas flow inside wafer gaps beyond diffusion, no gas-phase reactions, no heater controller, no radiation view-factor
network between zones, no reaction heat, no H₂ inhibition. Results are trends and first-order estimates until kinetics are calibrated.
