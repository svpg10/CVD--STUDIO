import * as THREE from "three";
import type { Component, GeometryRef } from "./types";

const DEG = Math.PI / 180;

export function localMatrix(c: Component): THREE.Matrix4 {
  const [x, y, z] = c.transform.position;
  const [rx, ry, rz] = c.transform.rotation_deg;
  return new THREE.Matrix4().compose(
    new THREE.Vector3(x, y, z),
    new THREE.Quaternion().setFromEuler(new THREE.Euler(rx * DEG, ry * DEG, rz * DEG, "XYZ")),
    new THREE.Vector3(1, 1, 1),
  );
}

/** Matrices in the *reactor frame* (the root component's own transform is excluded: it is applied once by the scene root). */
export function reactorFrameMatrices(comps: Component[]): Map<string, THREE.Matrix4> {
  const byId = new Map(comps.map((c) => [c.id, c]));
  const out = new Map<string, THREE.Matrix4>();
  const rec = (c: Component): THREE.Matrix4 => {
    const hit = out.get(c.id);
    if (hit) return hit;
    let m: THREE.Matrix4;
    if (c.parent_id === null) m = new THREE.Matrix4(); // root: identity in the reactor frame
    else {
      const p = byId.get(c.parent_id);
      m = (p ? rec(p) : new THREE.Matrix4()).clone().multiply(localMatrix(c));
    }
    out.set(c.id, m);
    return m;
  };
  comps.forEach(rec);
  return out;
}

export function rootMatrix(comps: Component[]): THREE.Matrix4 {
  const root = comps.find((c) => c.parent_id === null);
  return root ? localMatrix(root) : new THREE.Matrix4();
}

export interface ExplodeCtx {
  factor: number;
  tubeLength: number;
  nWafers: number;
  pitch: number;
}

/** Offset in the reactor frame for the exploded view. Wafers/supports separate by index so they actually spread apart. */
export function explodeOffset(c: Component, ctx: ExplodeCtx): THREE.Vector3 {
  if (ctx.factor <= 0) return new THREE.Vector3();
  if ((c.kind === "wafer" || c.kind === "support") && c.index !== null) {
    const dz = (c.index - (ctx.nWafers + 1) / 2) * ctx.factor * ctx.pitch * 2.2;
    return new THREE.Vector3(0, 0, dz);
  }
  const [x, y, z] = c.exploded_offset;
  const s = ctx.factor * 0.3 * ctx.tubeLength;
  return new THREE.Vector3(x * s, y * s, z * s);
}

// ---------------------------------------------------------------- geometry builders (Z is the primitive axis)
function lathe(profile: [number, number][], segments = 96): THREE.BufferGeometry {
  const pts = profile.map(([r, z]) => new THREE.Vector2(r, z));
  const g = new THREE.LatheGeometry(pts, segments);
  g.rotateX(Math.PI / 2); // lathe axis Y -> Z
  g.computeVertexNormals();
  return g;
}

function line(a: [number, number], b: [number, number], n: number): [number, number][] {
  const o: [number, number][] = [];
  for (let i = 0; i <= n; i++) o.push([a[0] + ((b[0] - a[0]) * i) / n, a[1] + ((b[1] - a[1]) * i) / n]);
  return o;
}

export function tubeGeometry(ri: number, ro: number, L: number, seg = 96): THREE.BufferGeometry {
  const h = L / 2;
  const zs = Math.max(2, Math.min(64, Math.round(L / 0.012)));
  const profile = [...line([ro, -h], [ro, h], zs), ...line([ri, h], [ri, -h], zs), [ro, -h] as [number, number]];
  return lathe(profile, seg);
}

export function cylinderGeometry(r: number, L: number, seg = 96): THREE.BufferGeometry {
  const h = L / 2;
  const zs = Math.max(1, Math.min(64, Math.round(L / 0.012)));
  return lathe([[0, -h], ...line([r, -h], [r, h], zs), [0, h]], seg);
}

export function coneGeometry(rb: number, rt: number, L: number, rbi: number, rti: number, seg = 96): THREE.BufferGeometry {
  const h = L / 2;
  const n = 6;
  return lathe([...line([rb, -h], [rt, h], n), [rti, h], ...line([rti, h], [rbi, -h], n), [rb, -h]], seg);
}

/** Wafer disc with a polar grid on both faces so radial vertex colours interpolate smoothly. */
export function waferGeometry(R: number, t: number, rings = 56, seg = 120): THREE.BufferGeometry {
  const pos: number[] = [];
  const idx: number[] = [];
  const faceOf: number[] = []; // 0 top, 1 bottom, 2 side
  const push = (x: number, y: number, z: number, f: number) => {
    pos.push(x, y, z);
    faceOf.push(f);
    return pos.length / 3 - 1;
  };
  const grid = (z: number, face: number, flip: boolean) => {
    const base = pos.length / 3;
    for (let i = 0; i <= rings; i++) {
      const r = (R * i) / rings;
      for (let j = 0; j <= seg; j++) {
        const a = (2 * Math.PI * j) / seg;
        push(r * Math.cos(a), r * Math.sin(a), z, face);
      }
    }
    for (let i = 0; i < rings; i++)
      for (let j = 0; j < seg; j++) {
        const a = base + i * (seg + 1) + j;
        const b = a + 1;
        const c = a + seg + 1;
        const d = c + 1;
        if (flip) idx.push(a, b, c, b, d, c);
        else idx.push(a, c, b, b, c, d);
      }
  };
  grid(t / 2, 0, false);
  grid(-t / 2, 1, true);
  const base = pos.length / 3;
  for (let j = 0; j <= seg; j++) {
    const a = (2 * Math.PI * j) / seg;
    push(R * Math.cos(a), R * Math.sin(a), t / 2, 2);
    push(R * Math.cos(a), R * Math.sin(a), -t / 2, 2);
  }
  for (let j = 0; j < seg; j++) {
    const a = base + 2 * j;
    idx.push(a, a + 1, a + 2, a + 1, a + 3, a + 2);
  }
  const g = new THREE.BufferGeometry();
  g.setAttribute("position", new THREE.Float32BufferAttribute(pos, 3));
  g.setAttribute("face", new THREE.Float32BufferAttribute(faceOf, 1));
  g.setIndex(idx);
  // analytic normals (the polar centre vertices are degenerate, so computeVertexNormals would leave some at zero)
  const nrm = new Float32Array(pos.length);
  for (let i = 0; i < faceOf.length; i++) {
    if (faceOf[i] === 0) nrm[3 * i + 2] = 1;
    else if (faceOf[i] === 1) nrm[3 * i + 2] = -1;
    else { const l = Math.hypot(pos[3 * i], pos[3 * i + 1]) || 1; nrm[3 * i] = pos[3 * i] / l; nrm[3 * i + 1] = pos[3 * i + 1] / l; }
  }
  g.setAttribute("normal", new THREE.BufferAttribute(nrm, 3));
  return g;
}

export function meshGeometry(vertices: number[][], faces: number[][]): THREE.BufferGeometry {
  const g = new THREE.BufferGeometry();
  g.setAttribute("position", new THREE.Float32BufferAttribute(vertices.flat(), 3));
  g.setIndex(faces.flat());
  g.computeVertexNormals();
  return g;
}

export function buildPrimitive(c: Component): THREE.BufferGeometry | null {
  const g: GeometryRef | null = c.geometry;
  if (!g) return null;
  const p = g.params;
  switch (g.type) {
    case "tube":
      return tubeGeometry(p.r_inner, p.r_outer, p.length);
    case "cylinder":
      return c.kind === "wafer" ? waferGeometry(p.radius, p.length) : cylinderGeometry(p.radius, p.length);
    case "cone":
      return coneGeometry(p.r_bottom, p.r_top, p.length, p.r_bottom_inner ?? 0, p.r_top_inner ?? 0);
    case "lathe":
      return lathe(p.profile as [number, number][]);
    case "box": {
      const [x, y, z] = p.size as number[];
      return new THREE.BoxGeometry(x, y, z);
    }
    default:
      return null; // mesh geometry loaded asynchronously from assets
  }
}

export interface MaterialLook {
  color: string;
  metalness: number;
  roughness: number;
  opacity: number;
  emissive?: string;
  emissiveIntensity?: number;
}

export const MATERIAL_LOOK: Record<string, MaterialLook> = {
  quartz: { color: "#bfe6f4", metalness: 0.0, roughness: 0.06, opacity: 0.24 },
  stainless_316: { color: "#9aa1aa", metalness: 0.92, roughness: 0.32, opacity: 1 },
  ceramic_fiber: { color: "#c9b79b", metalness: 0.0, roughness: 0.95, opacity: 1 },
  fecral: { color: "#ff9a4a", metalness: 0.2, roughness: 0.45, opacity: 1, emissive: "#ff5a0a", emissiveIntensity: 1.1 },
  alumina: { color: "#e9e4d8", metalness: 0.0, roughness: 0.7, opacity: 1 },
  silicon: { color: "#8b95a3", metalness: 0.85, roughness: 0.18, opacity: 1 },
  gas: { color: "#4aa3ff", metalness: 0.0, roughness: 1, opacity: 0.12 },
  boundary: { color: "#f2b84b", metalness: 0.0, roughness: 1, opacity: 0.35 },
};

export function look(materialId: string): MaterialLook {
  return MATERIAL_LOOK[materialId] ?? { color: "#aaaaaa", metalness: 0.5, roughness: 0.5, opacity: 1 };
}

/** Half-extents [hx, hy, hz] of a primitive in its local frame (null for mesh assets, bounded after load). */
export function componentExtent(c: Component): [number, number, number] | null {
  const g = c.geometry;
  if (!g) return null;
  const p = g.params;
  switch (g.type) {
    case "tube": return [p.r_outer, p.r_outer, p.length / 2];
    case "cylinder": return [p.radius, p.radius, p.length / 2];
    case "cone": return [Math.max(p.r_bottom, p.r_top), Math.max(p.r_bottom, p.r_top), p.length / 2];
    case "lathe": {
      const pr = p.profile as [number, number][];
      return [Math.max(...pr.map((q) => q[0])), Math.max(...pr.map((q) => q[0])), Math.max(...pr.map((q) => Math.abs(q[1])))];
    }
    case "box": return [p.size[0] / 2, p.size[1] / 2, p.size[2] / 2];
    default: return null;
  }
}

export const meshBounds = new Map<string, THREE.Box3>(); // filled when mesh assets load (local frame)

export function componentBox(c: Component, m: THREE.Matrix4): THREE.Box3 | null {
  const e = componentExtent(c);
  let local: THREE.Box3 | null = null;
  if (e) local = new THREE.Box3(new THREE.Vector3(-e[0], -e[1], -e[2]), new THREE.Vector3(e[0], e[1], e[2]));
  else if (c.geometry?.asset && meshBounds.has(c.geometry.asset)) local = meshBounds.get(c.geometry.asset)!.clone();
  return local ? local.applyMatrix4(m) : null;
}

export function visibleChain(c: Component, byId: Map<string, Component>): boolean {
  let cur: Component | undefined = c;
  while (cur) { if (!cur.visible) return false; cur = cur.parent_id ? byId.get(cur.parent_id) : undefined; }
  return true;
}
