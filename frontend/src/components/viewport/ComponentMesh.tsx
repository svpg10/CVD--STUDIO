"use client";
import { useEffect, useMemo, useState } from "react";
import * as THREE from "three";
import { Edges } from "@react-three/drei";
import type { ThreeEvent } from "@react-three/fiber";
import { api } from "@/lib/api";
import { useStore } from "@/lib/store";
import type { Component, FieldPayload } from "@/lib/types";
import { buildPrimitive, look, meshGeometry, meshBounds } from "@/lib/sceneMath";
import { colorFloat, normalise, type Range } from "@/lib/colormap";
import { waferSurfaceValue, type GeomCtx, type Sampler } from "@/lib/fieldSampling";

const assetCache = new Map<string, Promise<{ vertices: number[][]; faces: number[][] }>>();

function useMeshAsset(projectId: string, c: Component): THREE.BufferGeometry | null {
  const [g, setG] = useState<THREE.BufferGeometry | null>(null);
  const key = c.geometry?.type === "mesh" ? c.geometry.asset ?? null : null;
  useEffect(() => {
    if (!key) return;
    let alive = true;
    const ck = `${projectId}/${key}`;
    if (!assetCache.has(ck)) assetCache.set(ck, api.asset(projectId, key));
    assetCache.get(ck)!.then((a) => {
      if (!alive) return;
      const geo = meshGeometry(a.vertices, a.faces);
      geo.computeBoundingBox();
      if (geo.boundingBox) meshBounds.set(key, geo.boundingBox.clone());
      setG(geo);
    }).catch(() => assetCache.delete(ck));
    return () => { alive = false; };
  }, [projectId, key]);
  return g;
}

export interface MeshProps {
  c: Component;
  matrix: THREE.Matrix4;
  projectId: string;
  field: FieldPayload | null;
  range: Range;
  sampler: Sampler | null;
  ctx: GeomCtx;
  colorMode: "field" | "material";
  opacity: number;
  clip: THREE.Plane | null;
  onHover: (name: string | null) => void;
  onPick: (c: Component, e: ThreeEvent<MouseEvent>) => void;
}

function colorWafer(geo: THREE.BufferGeometry, field: FieldPayload, range: Range, idx0: number, ctx: GeomCtx): boolean {
  const pos = geo.getAttribute("position");
  const face = geo.getAttribute("face");
  const col = new Float32Array(pos.count * 3);
  let ok = false;
  for (let i = 0; i < pos.count; i++) {
    const r = Math.hypot(pos.getX(i), pos.getY(i)) * 1e3;
    const f = face.getX(i) === 1 ? "bottom" : "top";
    const v = waferSurfaceValue(field, idx0, f, r, ctx);
    if (v === null) { col[3 * i] = col[3 * i + 1] = col[3 * i + 2] = 0.6; continue; }
    ok = true;
    const [R, G, B] = colorFloat(normalise(v, range));
    col[3 * i] = R; col[3 * i + 1] = G; col[3 * i + 2] = B;
  }
  geo.setAttribute("color", new THREE.BufferAttribute(col, 3));
  return ok;
}

/** Colour a heater/tube by the prescribed wall setpoint (sampler at a mid-wall radius) along the reactor-frame z. */
function colorByZ(geo: THREE.BufferGeometry, matrix: THREE.Matrix4, sampler: Sampler, rMid: number, range: Range): boolean {
  const pos = geo.getAttribute("position");
  const col = new Float32Array(pos.count * 3);
  const v = new THREE.Vector3();
  let ok = false;
  for (let i = 0; i < pos.count; i++) {
    v.fromBufferAttribute(pos, i).applyMatrix4(matrix);
    const val = sampler(rMid, v.z);
    if (val === null) { col[3 * i] = col[3 * i + 1] = col[3 * i + 2] = 0.5; continue; }
    ok = true;
    const [R, G, B] = colorFloat(normalise(val, range));
    col[3 * i] = R; col[3 * i + 1] = G; col[3 * i + 2] = B;
  }
  geo.setAttribute("color", new THREE.BufferAttribute(col, 3));
  return ok;
}

const POLY_OFFSET: Record<string, number> = { insulation: 3, housing: 2, flange: 1, heater: 0, tube: 0 };

export function ComponentMesh(p: MeshProps) {
  const { c, matrix, field, range, sampler, ctx, colorMode, opacity, clip } = p;
  const meshAsset = useMeshAsset(p.projectId, c);
  const geoKey = JSON.stringify([c.geometry, c.kind]);
  const base = useMemo(() => (c.geometry?.type === "mesh" ? meshAsset : buildPrimitive(c)), [geoKey, meshAsset]); // eslint-disable-line react-hooks/exhaustive-deps
  const [hover, setHover] = useState(false);

  const { geo, vertexColors } = useMemo(() => {
    if (!base) return { geo: null, vertexColors: false };
    if (colorMode !== "field" || !field) return { geo: base, vertexColors: false };
    const g = base.clone();
    let ok = false;
    if (c.kind === "wafer" && c.index !== null) ok = colorWafer(g, field, range, c.index - 1, ctx);
    else if (field.name === "temperature" && sampler && (c.kind === "heater" || c.id === "process_tube")) {
      const rMid = c.kind === "heater" ? (ctx.heaterInner + ctx.heaterOuter) / 2 : (ctx.tubeRadius + ctx.tubeOuterRadius) / 2;
      ok = colorByZ(g, matrix, sampler, rMid, range);
    }
    if (!ok) { g.dispose(); return { geo: base, vertexColors: false }; }
    return { geo: g, vertexColors: true };
  }, [base, field, range.min, range.max, colorMode, c.kind, c.index, c.id, sampler, matrix]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => () => { if (geo && geo !== base) geo.dispose(); }, [geo, base]);

  if (!geo) return null;
  const lk = look(c.material_id);
  const isBoundary = c.kind === "boundary" || c.kind === "fluid_domain";
  const op = Math.min(1, lk.opacity * (isBoundary ? 1 : opacity));
  const transparent = op < 0.999;
  const sel = c.selected;
  const clipped = (e: ThreeEvent<MouseEvent>) => clip !== null && clip.distanceToPoint(e.point) < -1e-6;

  return (
    <mesh
      geometry={geo}
      matrixAutoUpdate={false}
      matrix={matrix}
      renderOrder={transparent ? 2 : 0}
      onClick={(e) => { if (clipped(e)) return; e.stopPropagation(); p.onPick(c, e); }}
      onPointerOver={(e) => { if (clipped(e)) return; e.stopPropagation(); setHover(true); p.onHover(c.name); document.body.style.cursor = "pointer"; }}
      onPointerOut={() => { setHover(false); p.onHover(null); document.body.style.cursor = ""; }}
    >
      <meshStandardMaterial
        color={vertexColors ? "#ffffff" : sel ? "#7db3ff" : lk.color}
        vertexColors={vertexColors}
        metalness={vertexColors ? 0.15 : lk.metalness}
        roughness={vertexColors ? 0.4 : lk.roughness}
        transparent={transparent}
        opacity={op}
        depthWrite={!transparent}
        side={THREE.DoubleSide}
        polygonOffset={(POLY_OFFSET[c.kind] ?? 0) > 0}
        polygonOffsetFactor={POLY_OFFSET[c.kind] ?? 0}
        polygonOffsetUnits={POLY_OFFSET[c.kind] ?? 0}
        emissive={sel ? "#2f6fe0" : hover ? "#33507a" : lk.emissive ?? "#000000"}
        emissiveIntensity={sel ? 0.55 : hover ? 0.4 : lk.emissive ? (lk.emissiveIntensity ?? 1) : 0}
        envMapIntensity={1.1}
      />
      {sel && <Edges threshold={20} color="#ffffff" />}
    </mesh>
  );
}
