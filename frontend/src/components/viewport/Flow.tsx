"use client";
import { useEffect, useMemo, useRef } from "react";
import * as THREE from "three";
import { useFrame } from "@react-three/fiber";
import { Line } from "@react-three/drei";
import type { FieldPayload } from "@/lib/types";
import { bilinear, type GeomCtx } from "@/lib/fieldSampling";
import { colorFloat, normalise } from "@/lib/colormap";

/** Streamlines and tracer particles from the solved annular velocity field u(r,z).
 *  The reduced-order model has purely axial flow; speed of the animation is scaled for visibility. */
export function Flow({ field, ctx, particles }: { field: FieldPayload; ctx: GeomCtx; particles: boolean }) {
  const zs = field.z_mm as number[], rs = field.r_mm as number[], U = field.values as number[][];
  const umax = field.max || 1;
  const u = (r: number, z: number) => bilinear(rs, zs, U, r * 1e3, z * 1e3);
  const radii = useMemo(() => [0.18, 0.5, 0.82].map((f) => ctx.waferRadius + f * (ctx.tubeRadius - ctx.waferRadius)), [ctx]);
  const nAng = 10;

  const lines = useMemo(() => {
    const pos: [number, number, number][] = [], col: [number, number, number][] = [];
    const z0 = zs[0] * 1e-3, z1 = zs[zs.length - 1] * 1e-3, n = 80;
    for (let a = 0; a < nAng; a++) {
      const th = (2 * Math.PI * a) / nAng;
      for (const r of radii) for (let k = 0; k < n; k++) {
        for (const kk of [k, k + 1]) {
          const z = z0 + ((z1 - z0) * kk) / n;
          pos.push([r * Math.cos(th), r * Math.sin(th), z]);
          const [R, G, B] = colorFloat(normalise(u(r, z) ?? 0, { min: 0, max: umax }));
          col.push([R, G, B]);
        }
      }
    }
    return { pos, col };
  }, [field, ctx]); // eslint-disable-line react-hooks/exhaustive-deps
  // Round, soft-edged particle sprite instead of square GL points.
  const dot = useMemo(() => {
    const c = document.createElement("canvas"); c.width = c.height = 64;
    const g = c.getContext("2d")!, grd = g.createRadialGradient(32, 32, 0, 32, 32, 32);
    grd.addColorStop(0, "rgba(255,255,255,1)"); grd.addColorStop(0.6, "rgba(255,255,255,0.9)"); grd.addColorStop(1, "rgba(255,255,255,0)");
    g.fillStyle = grd; g.fillRect(0, 0, 64, 64);
    return new THREE.CanvasTexture(c);
  }, []);
  useEffect(() => () => dot.dispose(), [dot]);

  const N = 360;
  const pts = useRef<THREE.Points>(null);
  const state = useMemo(() => {
    const th = new Float32Array(N), r = new Float32Array(N), z = new Float32Array(N);
    const z0 = zs[0] * 1e-3, z1 = zs[zs.length - 1] * 1e-3;
    for (let i = 0; i < N; i++) {
      th[i] = Math.random() * 2 * Math.PI;
      r[i] = ctx.waferRadius + (0.05 + 0.9 * Math.random()) * (ctx.tubeRadius - ctx.waferRadius);
      z[i] = z0 + Math.random() * (z1 - z0);
    }
    return { th, r, z, z0, z1 };
  }, [field, ctx]); // eslint-disable-line react-hooks/exhaustive-deps
  const pg = useMemo(() => {
    const g = new THREE.BufferGeometry();
    g.setAttribute("position", new THREE.BufferAttribute(new Float32Array(N * 3), 3));
    g.setAttribute("color", new THREE.BufferAttribute(new Float32Array(N * 3), 3));
    return g;
  }, []);
  useFrame((_, dt) => {
    if (!particles || !pts.current) return;
    const { th, r, z, z0, z1 } = state;
    const scale = (z1 - z0) / 6 / umax; // mean transit ≈ 6 s on screen
    const p = pg.getAttribute("position") as THREE.BufferAttribute, c = pg.getAttribute("color") as THREE.BufferAttribute;
    for (let i = 0; i < N; i++) {
      const v = u(r[i], z[i]) ?? 0;
      z[i] += v * scale * Math.min(dt, 0.05);
      if (z[i] > z1) z[i] = z0;
      p.setXYZ(i, r[i] * Math.cos(th[i]), r[i] * Math.sin(th[i]), z[i]);
      const [R, G, B] = colorFloat(normalise(v, { min: 0, max: umax }));
      c.setXYZ(i, R, G, B);
    }
    p.needsUpdate = true; c.needsUpdate = true;
  });
  useEffect(() => () => pg.dispose(), [pg]);

  return (
    <group>
      <Line points={lines.pos} vertexColors={lines.col} segments lineWidth={1.5} transparent opacity={0.7} toneMapped={false} depthWrite={false} renderOrder={4} />
      {particles && (
        <points ref={pts} geometry={pg} renderOrder={5} frustumCulled={false}>
          <pointsMaterial size={7} sizeAttenuation={false} vertexColors toneMapped={false} map={dot} transparent alphaTest={0.05} depthWrite={false} />
        </points>
      )}
    </group>
  );
}
