// Pure functions that turn backend field payloads into per-location values for display.
// They only *resample* solver output (no physics is computed here).
import type { FieldPayload } from "./types";
import { type Range } from "./colormap";

export type Sampler = (r_m: number, z_m: number) => number | null;

function lowerIndex(a: number[], x: number): number {
  let lo = 0, hi = a.length - 1;
  if (x <= a[0]) return 0;
  if (x >= a[hi]) return hi - 1;
  while (hi - lo > 1) {
    const m = (lo + hi) >> 1;
    if (a[m] <= x) lo = m; else hi = m;
  }
  return lo;
}

export function interp1(xs: number[], ys: number[], x: number): number {
  if (xs.length === 1) return ys[0];
  const i = lowerIndex(xs, x);
  const t = (x - xs[i]) / (xs[i + 1] - xs[i] || 1);
  return ys[i] + (ys[i + 1] - ys[i]) * Math.min(1, Math.max(0, t));
}

/** Bilinear interpolation on a rectilinear grid values[iy][ix]; returns null outside or on NaN cells. */
export function bilinear(xs: number[], ys: number[], values: (number | null)[][], x: number, y: number): number | null {
  if (x < xs[0] || x > xs[xs.length - 1] || y < ys[0] || y > ys[ys.length - 1]) return null;
  const i = lowerIndex(xs, x), j = lowerIndex(ys, y);
  const tx = (x - xs[i]) / (xs[i + 1] - xs[i] || 1), ty = (y - ys[j]) / (ys[j + 1] - ys[j] || 1);
  const v00 = values[j][i], v10 = values[j][i + 1], v01 = values[j + 1][i], v11 = values[j + 1][i + 1];
  if ([v00, v10, v01, v11].some((v) => v === null || !Number.isFinite(v as number))) return null;
  return (v00 as number) * (1 - tx) * (1 - ty) + (v10 as number) * tx * (1 - ty) + (v01 as number) * (1 - tx) * ty + (v11 as number) * tx * ty;
}

export interface GeomCtx {
  tubeRadius: number;      // inner radius of the process tube [m]
  tubeOuterRadius: number;
  heaterInner: number;
  heaterOuter: number;
  waferRadius: number;
  waferThickness: number;
  waferZ: number[];        // reactor-frame centres [m]
  pitch: number;
  tubeLength: number;
  twoD: boolean;
}

export function effectiveRange(f: FieldPayload | null, mode: "auto" | "manual", mn: number, mx: number): Range {
  if (!f) return { min: 0, max: 1 };
  let lo = mode === "manual" ? mn : f.name === "temperature" && f.min_all !== undefined ? f.min_all : f.min;
  let hi = mode === "manual" ? mx : f.name === "temperature" && f.max_all !== undefined ? f.max_all : f.max;
  if (!(hi > lo)) { lo -= 0.5; hi += 0.5; }
  return { min: lo, max: hi };
}

/** Per-point sampler on the (r, z) half-plane for every field that has a spatial representation. */
export function buildSampler(f: FieldPayload | null, g: GeomCtx): Sampler | null {
  if (!f) return null;
  const mm = (v: number) => v * 1e3;
  switch (f.name) {
    case "temperature": {
      const gr = f.grid; // FEM field on a regular (r,z) grid [mm]
      const wall = f.wall_full, ann = f.annulus_profile;
      return (r, z) => {
        const rmm = mm(r), zmm = mm(z);
        if (r <= g.waferRadius && gr) {
          const v = bilinear(gr.r_mm, gr.z_mm, gr.T, rmm, zmm);
          if (v !== null) return v;
        }
        if (r > g.waferRadius && r <= g.tubeRadius && ann) {
          const zs = ann.z.map(mm);
          if (zmm >= zs[0] && zmm <= zs[zs.length - 1]) return interp1(zs, ann.T, zmm);
        }
        if (wall && ((r > g.tubeRadius && r <= g.tubeOuterRadius) || (r >= g.heaterInner && r <= g.heaterOuter))) {
          return interp1(wall.z_mm, wall.T, zmm);
        }
        return null;
      };
    }
    case "pressure": {
      const zs = f.z_mm as number[], P = f.values as number[];
      return (r, z) => (r <= g.tubeRadius && mm(z) >= zs[0] && mm(z) <= zs[zs.length - 1] ? interp1(zs, P, mm(z)) : null);
    }
    case "velocity": {
      const zs = f.z_mm as number[], rs = f.r_mm as number[], U = f.values as number[][];
      return (r, z) => (r > g.waferRadius && r <= g.tubeRadius ? bilinear(rs, zs, U, mm(r), mm(z)) : null);
    }
    case "concentration": {
      const zs = f.z_mm as number[], Ca = f.annulus as number[], bounds = f.slab_bounds_mm as number[];
      const rc = f.rc_mm as number[], gap = f.gap as number[][];
      return (r, z) => {
        const zmm = mm(z);
        if (zmm < bounds[0] || zmm > bounds[bounds.length - 1]) return null;
        if (r > g.waferRadius && r <= g.tubeRadius) return interp1(zs, Ca, zmm);
        if (r <= g.waferRadius) {
          // inside the stack: gap concentration; wafers themselves are solid -> no gas value
          for (const wz of g.waferZ) if (Math.abs(z - wz) < g.waferThickness / 2) return null;
          let k = 0;
          while (k < bounds.length - 2 && zmm > bounds[k + 1]) k++;
          return interp1(rc, gap[k], mm(r));
        }
        return null;
      };
    }
    case "film_thickness":
    case "deposition_rate": {
      if (!g.twoD) return null;
      // 2D section view: each wafer is drawn as an exaggerated strip coloured by its front-face radial profile
      const rc = f.rc_mm as number[], front = f.front as number[][];
      const strip = Math.min(g.pitch * 0.2, 0.008);
      return (r, z) => {
        if (r > g.waferRadius) return null;
        for (let i = 0; i < g.waferZ.length; i++) if (Math.abs(z - g.waferZ[i]) < strip / 2) return interp1(rc, front[i], mm(r));
        return null;
      };
    }
    default:
      return null;
  }
}

/** Value for a wafer surface at radius r (mm) for the surface-defined fields. Returns null when not applicable. */
export function waferSurfaceValue(f: FieldPayload | null, waferIdx0: number, face: "top" | "bottom", r_mm: number, g: GeomCtx): number | null {
  if (!f) return null;
  switch (f.name) {
    case "film_thickness":
    case "deposition_rate": {
      const arr = (face === "top" ? f.front : f.back) as number[][];
      return interp1(f.rc_mm, arr[waferIdx0], r_mm);
    }
    case "temperature": {
      if (!f.grid) return null;
      return bilinear(f.grid.r_mm, f.grid.z_mm, f.grid.T, r_mm, g.waferZ[waferIdx0] * 1e3);
    }
    case "pressure":
      return interp1(f.z_mm, f.values, g.waferZ[waferIdx0] * 1e3);
    case "concentration": {
      const k = face === "top" ? waferIdx0 + 1 : waferIdx0;
      return interp1(f.rc_mm, f.gap[k], r_mm);
    }
    default:
      return null;
  }
}

export function heaterTemperature(f: FieldPayload | null, zStart_m: number, zEnd_m: number): number | null {
  if (!f || f.name !== "temperature" || !f.wall_full) return null;
  const zs = f.wall_full.z_mm as number[], T = f.wall_full.T as number[];
  let s = 0, n = 0;
  for (let i = 0; i < zs.length; i++) if (zs[i] >= zStart_m * 1e3 && zs[i] <= zEnd_m * 1e3) { s += T[i]; n++; }
  return n ? s / n : null;
}
