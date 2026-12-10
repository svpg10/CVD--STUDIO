"use client";
import { useEffect, useMemo } from "react";
import * as THREE from "three";
import { colorFloat, normalise } from "@/lib/colormap";
import type { FieldPayload } from "@/lib/types";

/** The solved 2D axisymmetric (r,z) thermal mesh drawn on the X–Z plane, mirrored about the axis.
 *  Filled + coloured by element quality when the quality field is active, wireframe otherwise. */
export function MeshOverlay({ mesh, filled }: { mesh: FieldPayload; filled: boolean }) {
  const nodes: number[][] = mesh.mesh.nodes, tris: number[][] = mesh.mesh.tris, q: number[] = mesh.values;
  const geo = useMemo(() => {
    const pos: number[] = [], col: number[] = [];
    for (const sgn of [1, -1]) {
      tris.forEach((t, ti) => {
        const [R, G, B] = filled ? colorFloat(normalise(q[ti], { min: mesh.min, max: Math.max(mesh.max, mesh.min + 1e-9) })) : [0.78, 0.85, 1];
        const ps = t.map((i) => [sgn * nodes[i][0], 0.0006, nodes[i][1]]);
        if (filled) ps.forEach((p) => { pos.push(...p); col.push(R, G, B); });
        else [[0, 1], [1, 2], [2, 0]].forEach(([a, b]) => { pos.push(...ps[a], ...ps[b]); col.push(R, G, B, R, G, B); });
      });
    }
    const g = new THREE.BufferGeometry();
    g.setAttribute("position", new THREE.Float32BufferAttribute(pos, 3));
    g.setAttribute("color", new THREE.Float32BufferAttribute(col, 3));
    return g;
  }, [nodes, tris, q, filled, mesh.min, mesh.max]);
  useEffect(() => () => geo.dispose(), [geo]);
  return filled ? (
    <mesh geometry={geo} renderOrder={6}><meshBasicMaterial vertexColors side={THREE.DoubleSide} toneMapped={false} polygonOffset polygonOffsetFactor={-3} /></mesh>
  ) : (
    <lineSegments geometry={geo} renderOrder={6}><lineBasicMaterial vertexColors transparent opacity={0.6} toneMapped={false} /></lineSegments>
  );
}
