"use client";
import { useMemo } from "react";
import * as THREE from "three";
import { useStore } from "@/lib/store";
import { reactorFrameMatrices, rootMatrix, explodeOffset, componentBox, visibleChain } from "@/lib/sceneMath";
import type { GeomCtx } from "@/lib/fieldSampling";
import type { Component } from "@/lib/types";

export interface SceneModel {
  comps: Component[];
  byId: Map<string, Component>;
  root: THREE.Matrix4;
  base: Map<string, THREE.Matrix4>;      // reactor-frame, no explode
  placed: Map<string, THREE.Matrix4>;    // reactor-frame, with explode
  ctx: GeomCtx;
}

export function useSceneModel(): SceneModel | null {
  const project = useStore((s) => s.project);
  const exploded = useStore((s) => s.exploded);
  const viewMode = useStore((s) => s.viewMode);
  return useMemo(() => {
    if (!project) return null;
    const comps = project.assembly.components;
    const byId = new Map(comps.map((c) => [c.id, c]));
    const base = reactorFrameMatrices(comps);
    const rs = project.reactor;
    const nW = rs.n_wafers;
    const ex = { factor: exploded, tubeLength: rs.tube_length_m, nWafers: nW, pitch: rs.pitch_m };
    const placed = new Map<string, THREE.Matrix4>();
    const off = (c: Component): THREE.Vector3 => {
      // children inherit the parent's explode offset; wafers/supports use per-index separation
      let v = explodeOffset(c, ex);
      let cur = c;
      while (cur.parent_id) {
        const p = byId.get(cur.parent_id);
        if (!p) break;
        if (p.parent_id !== null) v = v.clone().add(explodeOffset(p, ex));
        cur = p;
      }
      return v;
    };
    for (const c of comps) placed.set(c.id, new THREE.Matrix4().makeTranslation(off(c)).multiply(base.get(c.id)!));
    const wafers = comps.filter((c) => c.kind === "wafer").sort((a, b) => (a.index ?? 0) - (b.index ?? 0));
    const waferZ = wafers.map((w) => new THREE.Vector3().setFromMatrixPosition(base.get(w.id)!).z);
    const heater = comps.find((c) => c.kind === "heater");
    const tube = comps.find((c) => c.id === "process_tube");
    const ctx: GeomCtx = {
      tubeRadius: rs.tube_inner_radius_m,
      tubeOuterRadius: rs.tube_inner_radius_m + rs.tube_wall_m,
      heaterInner: heater?.geometry?.params.r_inner ?? rs.tube_inner_radius_m + rs.tube_wall_m,
      heaterOuter: heater?.geometry?.params.r_outer ?? rs.tube_inner_radius_m + rs.tube_wall_m,
      waferRadius: rs.wafer_diameter_m / 2,
      waferThickness: rs.wafer_thickness_m,
      waferZ,
      pitch: rs.pitch_m,
      tubeLength: tube?.geometry?.params.length ?? rs.tube_length_m,
      twoD: viewMode === "2d",
    };
    return { comps, byId, root: rootMatrix(comps), base, placed, ctx };
  }, [project, exploded, viewMode]);
}

/** World-space box of the (visible / selected) components. */
export function sceneBounds(m: SceneModel, selectedOnly: boolean): THREE.Box3 {
  const box = new THREE.Box3();
  for (const c of m.comps) {
    if (!c.geometry || !c.visible || !visibleChain(c, m.byId)) continue;
    if (selectedOnly && !c.selected) continue;
    if (!selectedOnly && (c.kind === "boundary" || c.kind === "fluid_domain" || c.kind === "solid_domain")) continue;
    const b = componentBox(c, m.root.clone().multiply(m.placed.get(c.id)!));
    if (b) box.union(b);
  }
  if (box.isEmpty()) box.set(new THREE.Vector3(-0.3, -0.3, -0.1), new THREE.Vector3(0.3, 0.3, 0.7));
  return box;
}
