"use client";
import { useEffect, useMemo } from "react";
import * as THREE from "three";
import type { ThreeEvent } from "@react-three/fiber";
import type { Sampler, GeomCtx } from "@/lib/fieldSampling";
import { colorFloat, normalise, type Range } from "@/lib/colormap";
import type { SlicePlane } from "@/lib/store";

/** A coloured cut-plane built purely from the solver-field sampler (cells with no data are omitted). */
export function FieldSlice({ plane, axialPos, sampler, range, ctx, halfWidth, onPick }: {
  plane: Exclude<SlicePlane, "none">; axialPos: number; sampler: Sampler; range: Range; ctx: GeomCtx; halfWidth: number;
  onPick: (pt: THREE.Vector3) => void;
}) {
  const geo = useMemo(() => {
    const L = ctx.tubeLength;
    const pos: number[] = [], col: number[] = [], idx: number[] = [];
    const valid: boolean[] = [];
    const eps = 2e-4; // sit just inside the kept half-space
    const zc = axialPos * L;
    const nu = plane === "axial" ? 120 : 180, nv = plane === "axial" ? 120 : 260;
    for (let j = 0; j <= nv; j++) {
      for (let i = 0; i <= nu; i++) {
        const u = -halfWidth + (2 * halfWidth * i) / nu;
        let x = 0, y = 0, z = 0, r = 0;
        if (plane === "xz") { const v = (L * j) / nv; x = u; y = eps; z = v; r = Math.abs(u); }
        else if (plane === "yz") { const v = (L * j) / nv; x = eps; y = u; z = v; r = Math.abs(u); }
        else { const w = -halfWidth + (2 * halfWidth * j) / nv; x = u; y = w; z = zc + eps; r = Math.hypot(u, w); }
        const val = sampler(r, plane === "axial" ? zc : z);
        pos.push(x, y, z);
        if (val === null) { col.push(0, 0, 0); valid.push(false); }
        else { const [R, G, B] = colorFloat(normalise(val, range)); col.push(R, G, B); valid.push(true); }
      }
    }
    const W = nu + 1;
    for (let j = 0; j < nv; j++) for (let i = 0; i < nu; i++) {
      const a = j * W + i, b = a + 1, c = a + W, d = c + 1;
      if (valid[a] && valid[b] && valid[c] && valid[d]) idx.push(a, b, c, b, d, c);
    }
    const g = new THREE.BufferGeometry();
    g.setAttribute("position", new THREE.Float32BufferAttribute(pos, 3));
    g.setAttribute("color", new THREE.Float32BufferAttribute(col, 3));
    g.setIndex(idx);
    return g;
  }, [plane, axialPos, sampler, range.min, range.max, ctx, halfWidth]);
  useEffect(() => () => geo.dispose(), [geo]);
  return (
    <mesh geometry={geo} renderOrder={3}
      onClick={(e: ThreeEvent<MouseEvent>) => { e.stopPropagation(); onPick(e.object.worldToLocal(e.point.clone())); }}>
      <meshBasicMaterial vertexColors side={THREE.DoubleSide} polygonOffset polygonOffsetFactor={-2} polygonOffsetUnits={-2} toneMapped={false} />
    </mesh>
  );
}
