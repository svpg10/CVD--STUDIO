import { describe, it, expect } from "vitest";
import * as THREE from "three";
import { colorAt, normalise, niceTicks, formatValue, THERMAL_STOPS } from "../../src/lib/colormap";
import { bilinear, interp1, buildSampler, waferSurfaceValue, effectiveRange, type GeomCtx } from "../../src/lib/fieldSampling";
import { reactorFrameMatrices, explodeOffset, waferGeometry, tubeGeometry, coneGeometry, buildPrimitive, componentExtent, rootMatrix } from "../../src/lib/sceneMath";
import { waferGrid } from "../../src/components/charts/ThicknessPanel";
import { wafersToShow } from "../../src/components/charts/RadialPanel";
import type { Component } from "../../src/lib/types";

const comp = (o: Partial<Component>): Component => ({
  id: "x", name: "x", kind: "housing", parent_id: null, material_id: "quartz", geometry: null, transform: { position: [0, 0, 0], rotation_deg: [0, 0, 0] },
  visible: true, selected: false, index: null, exploded_offset: [0, 0, 0], props: {}, ...o,
});
const ctx: GeomCtx = { tubeRadius: 0.2, tubeOuterRadius: 0.204, heaterInner: 0.212, heaterOuter: 0.224, waferRadius: 0.15, waferThickness: 0.001, waferZ: [0.1, 0.2], pitch: 0.1, tubeLength: 0.5, twoD: false };

describe("colormap", () => {
  it("hits the end stops and is monotone in hue order", () => {
    expect(colorAt(0)).toEqual(THERMAL_STOPS[0][1]);
    expect(colorAt(1)).toEqual(THERMAL_STOPS[THERMAL_STOPS.length - 1][1]);
    expect(colorAt(2)).toEqual(colorAt(1));
    expect(colorAt(NaN)).toEqual(colorAt(0));
    expect(colorAt(0.5)[1]).toBeGreaterThan(200); // green mid-scale
  });
  it("normalises and builds ticks spanning the range", () => {
    expect(normalise(5, { min: 0, max: 10 })).toBe(0.5);
    expect(normalise(5, { min: 3, max: 3 })).toBe(0.5);
    const t = niceTicks({ min: 100, max: 200 }, 5);
    expect(t[0]).toBe(100); expect(t[4]).toBe(200); expect(t.length).toBe(5);
  });
  it("formats values", () => {
    expect(formatValue(null)).toBe("—");
    expect(formatValue(412.3456, 4)).toBe("412.3");
    expect(formatValue(1e-6, 3)).toBe("1.00e-6");
  });
});

describe("sampling", () => {
  it("interp1 interpolates and clamps", () => {
    expect(interp1([0, 1, 2], [0, 10, 20], 0.5)).toBeCloseTo(5);
    expect(interp1([0, 1, 2], [0, 10, 20], 5)).toBeCloseTo(20);
    expect(interp1([3], [7], 1)).toBe(7);
  });
  it("bilinear is exact for linear fields and null outside / on NaN", () => {
    const xs = [0, 1, 2], ys = [0, 1];
    const v = ys.map((y) => xs.map((x) => 2 * x + 3 * y));
    expect(bilinear(xs, ys, v, 1.5, 0.5)).toBeCloseTo(2 * 1.5 + 3 * 0.5);
    expect(bilinear(xs, ys, v, 3, 0.5)).toBeNull();
    v[0][1] = null as any;
    expect(bilinear(xs, ys, v, 0.5, 0.5)).toBeNull();
  });
  it("temperature sampler uses FEM grid in stack, annulus profile, then wall BC", () => {
    const f: any = { name: "temperature", min: 800, max: 900, grid: { r_mm: [0, 150], z_mm: [100, 300], T: [[850, 850], [850, 850]] },
      annulus_profile: { z: [0.1, 0.3], T: [860, 860] }, wall_full: { z_mm: [0, 500], T: [900, 900] } };
    const s = buildSampler(f, ctx)!;
    expect(s(0.05, 0.2)).toBeCloseTo(850);
    expect(s(0.17, 0.2)).toBeCloseTo(860);
    expect(s(0.218, 0.2)).toBeCloseTo(900);
    expect(s(0.3, 0.2)).toBeNull();
  });
  it("concentration sampler gives no gas value inside a wafer", () => {
    const f: any = { name: "concentration", min: 0, max: 1, z_mm: [0, 500], annulus: [1, 1], slab_bounds_mm: [50, 150, 250], rc_mm: [0, 150], gap: [[0.5, 0.2], [0.4, 0.1]] };
    const s = buildSampler(f, ctx)!;
    expect(s(0.05, 0.1)).toBeNull();           // inside wafer at z=0.1
    expect(s(0.0, 0.12)).toBeCloseTo(0.5, 1);  // gap
    expect(s(0.17, 0.12)).toBeCloseTo(1);      // annulus
    expect(s(0.17, 0.01)).toBeNull();          // outside the stack slab range
  });
  it("film sampler only exists in 2D and strips follow wafer z", () => {
    const f: any = { name: "film_thickness", min: 0, max: 1, rc_mm: [0, 150], front: [[10, 20], [30, 40]], back: [[10, 20], [30, 40]] };
    expect(buildSampler(f, ctx)).toBeNull();
    const s = buildSampler(f, { ...ctx, twoD: true })!;
    expect(s(0.15, 0.1)).toBeCloseTo(20);
    expect(s(0.15, 0.15)).toBeNull();
  });
  it("wafer surface values pick the right face / gap", () => {
    const f: any = { name: "film_thickness", rc_mm: [0, 150], front: [[1, 2]], back: [[3, 4]] };
    expect(waferSurfaceValue(f, 0, "top", 150, ctx)).toBeCloseTo(2);
    expect(waferSurfaceValue(f, 0, "bottom", 0, ctx)).toBeCloseTo(3);
    expect(waferSurfaceValue({ name: "velocity" } as any, 0, "top", 0, ctx)).toBeNull();
  });
  it("effective range handles manual and degenerate ranges", () => {
    expect(effectiveRange({ name: "pressure", min: 5, max: 5 } as any, "auto", 0, 1)).toEqual({ min: 4.5, max: 5.5 });
    expect(effectiveRange({ name: "pressure", min: 5, max: 9 } as any, "manual", 1, 2)).toEqual({ min: 1, max: 2 });
    expect(effectiveRange({ name: "temperature", min: 800, max: 850, min_all: 700, max_all: 900 } as any, "auto", 0, 1)).toEqual({ min: 700, max: 900 });
  });
});

describe("scene math", () => {
  it("composes parent/child transforms in the reactor frame and excludes the root", () => {
    const root = comp({ id: "r", transform: { position: [5, 5, 5], rotation_deg: [0, 90, 0] } });
    const a = comp({ id: "a", parent_id: "r", transform: { position: [0, 0, 1], rotation_deg: [0, 0, 0] } });
    const b = comp({ id: "b", parent_id: "a", transform: { position: [0, 0, 2], rotation_deg: [0, 0, 0] } });
    const m = reactorFrameMatrices([root, a, b]);
    expect(new THREE.Vector3().setFromMatrixPosition(m.get("b")!).z).toBeCloseTo(3);
    expect(new THREE.Vector3().setFromMatrixPosition(m.get("r")!).length()).toBe(0);
    expect(new THREE.Vector3().setFromMatrixPosition(rootMatrix([root, a, b])).x).toBe(5);
  });
  it("explodes wafers per index so adjacent wafers separate", () => {
    const ctx2 = { factor: 1, tubeLength: 0.5, nWafers: 6, pitch: 0.03 };
    const w = (i: number) => explodeOffset(comp({ kind: "wafer", index: i }), ctx2).z;
    expect(w(2) - w(1)).toBeGreaterThan(0.03);
    expect(w(1)).toBeLessThan(0);
    expect(w(6)).toBeGreaterThan(0);
    expect(explodeOffset(comp({ kind: "wafer", index: 3 }), { ...ctx2, factor: 0 }).length()).toBe(0);
  });
  it("wafer geometry has two faces with polar grid and per-vertex face ids", () => {
    const g = waferGeometry(0.15, 0.00075, 8, 16);
    const face = g.getAttribute("face");
    const ids = new Set(Array.from({ length: face.count }, (_, i) => face.getX(i)));
    expect([...ids].sort()).toEqual([0, 1, 2]);
    g.computeBoundingBox();
    expect(g.boundingBox!.max.x).toBeCloseTo(0.15);
    expect(g.boundingBox!.max.z).toBeCloseTo(0.000375);
    const n = g.getAttribute("normal");
    // top-face normals point +z
    for (let i = 0; i < face.count; i++) if (face.getX(i) === 0) { expect(n.getZ(i)).toBeGreaterThan(0.9); break; }
  });
  it("tube and cone are hollow, axis along z", () => {
    const t = tubeGeometry(0.2, 0.204, 0.5, 32); t.computeBoundingBox();
    expect(t.boundingBox!.max.z).toBeCloseTo(0.25); expect(t.boundingBox!.max.x).toBeCloseTo(0.204);
    const pos = t.getAttribute("position");
    let rmin = 1; for (let i = 0; i < pos.count; i++) rmin = Math.min(rmin, Math.hypot(pos.getX(i), pos.getY(i)));
    expect(rmin).toBeCloseTo(0.2);
    const c = coneGeometry(0.02, 0.2, 0.03, 0.015, 0.19, 32); c.computeBoundingBox();
    expect(c.boundingBox!.max.x).toBeCloseTo(0.2);
  });
  it("primitive dispatch and extents", () => {
    const c = comp({ kind: "tube", geometry: { type: "tube", params: { r_inner: 0.1, r_outer: 0.11, length: 0.4 } } });
    expect(buildPrimitive(c)).not.toBeNull();
    expect(componentExtent(c)).toEqual([0.11, 0.11, 0.2]);
    expect(buildPrimitive(comp({ geometry: { type: "mesh", params: {}, asset: "a" } }))).toBeNull();
  });
});

describe("chart helpers", () => {
  it("waferGrid masks outside the wafer and is radially symmetric", () => {
    const r = [1, 3, 5, 7, 9], v = [10, 20, 30, 40, 50];
    const g = waferGrid(r, v, 21);
    const n = g.xs.length, mid = (n - 1) / 2;
    expect(g.z[0][0]).toBeNull();
    expect(g.z[mid][mid] as number).toBeCloseTo(10, 0);
    expect(g.z[mid][n - 2] as number).toBeCloseTo(g.z[n - 2][mid] as number, 6);
  });
  it("wafersToShow: selection wins, else first/mid/last", () => {
    expect(wafersToShow(6, [2, 4])).toEqual([2, 4]);
    expect(wafersToShow(6, [])).toEqual([1, 3, 6]);
    expect(wafersToShow(1, [])).toEqual([1]);
  });
});
