"use client";
import { useEffect, useMemo, useRef } from "react";
import * as THREE from "three";
import { useThree } from "@react-three/fiber";
import { Environment, Lightformer, OrbitControls, OrthographicCamera, PerspectiveCamera, GizmoHelper, GizmoViewport, Html } from "@react-three/drei";
import { useStore, currentField } from "@/lib/store";
import { buildSampler, effectiveRange } from "@/lib/fieldSampling";
import { visibleChain } from "@/lib/sceneMath";
import { useSceneModel, sceneBounds, type SceneModel } from "./useScene";
import { ComponentMesh } from "./ComponentMesh";
import { FieldSlice } from "./FieldSlice";
import { Flow } from "./Flow";
import { Tools } from "./Tools";
import { MeshOverlay } from "./MeshOverlay";

const VIEWS: Record<string, [number, number, number]> = {
  iso: [1, -1.15, 0.75], front: [0, -1, 0], back: [0, 1, 0], left: [-1, 0, 0], right: [1, 0, 0], top: [0.0001, -0.0001, 1], bottom: [0.0001, 0.0001, -1],
};

function CameraRig({ model }: { model: SceneModel }) {
  const cmd = useStore((s) => s.cameraCmd);
  const viewMode = useStore((s) => s.viewMode);
  const camera = useThree((s) => s.camera);
  const controls = useThree((s) => s.controls) as any;
  const size = useThree((s) => s.size);
  const last = useRef(-1);
  const modelRef = useRef(model);
  modelRef.current = model;

  const apply = (dir: THREE.Vector3, selectedOnly: boolean, keepDir = false) => {
    const box = sceneBounds(modelRef.current, selectedOnly);
    const c = box.getCenter(new THREE.Vector3());
    const s = box.getSize(new THREE.Vector3());
    const rad = Math.max(0.05, s.length() / 2);
    const target = c;
    const d = keepDir ? camera.position.clone().sub(controls?.target ?? c).normalize() : dir.clone().normalize();
    camera.up.set(0, 0, 1);
    if ((camera as THREE.PerspectiveCamera).isPerspectiveCamera) {
      const pc = camera as THREE.PerspectiveCamera;
      const dist = (rad / Math.sin((pc.fov * Math.PI) / 360)) * 0.8; // the bounding sphere overstates the reactor silhouette, so fit tighter
      camera.position.copy(target).addScaledVector(d, dist);
      pc.near = dist / 200; pc.far = dist * 40; pc.updateProjectionMatrix();
    } else {
      const oc = camera as THREE.OrthographicCamera;
      camera.position.copy(target).addScaledVector(d, rad * 4);
      oc.near = -rad * 20; oc.far = rad * 20;
      // fit by projected extents
      oc.zoom = (0.86 * Math.min(size.width, size.height)) / (2 * rad);
      if (viewMode === "2d") {
        const ext = s.x > s.y ? s.x : s.y;
        oc.zoom = Math.min((0.9 * size.width) / Math.max(ext, 1e-3), (0.9 * size.height) / Math.max(s.z, 1e-3));
        if (modelRef.current.ctx && modelRef.current.root.elements[0] < 0.5) oc.zoom = Math.min((0.9 * size.width) / Math.max(s.x, 1e-3), (0.9 * size.height) / Math.max(s.z, 1e-3));
      }
      oc.updateProjectionMatrix();
    }
    camera.lookAt(target);
    if (controls) { controls.target.copy(target); controls.update(); }
  };

  const applied = useRef<{ n: number; cam: unknown; ctl: unknown } | null>(null);
  useEffect(() => {
    if (!controls) return;
    const prev = applied.current;
    if (prev && prev.n === cmd.nonce && prev.cam === camera && prev.ctl === controls) return;
    const camChanged = !prev || prev.cam !== camera || prev.ctl !== controls;
    applied.current = { n: cmd.nonce, cam: camera, ctl: controls };
    last.current = cmd.nonce;
    if (camChanged) { apply(new THREE.Vector3(...(viewMode === "2d" ? VIEWS.front : VIEWS.iso)), false); return; }
    if (cmd.type === "view") apply(new THREE.Vector3(...(VIEWS[String(cmd.arg)] ?? VIEWS.iso)), false);
    else if (cmd.type === "fit") apply(new THREE.Vector3(...VIEWS.iso), false, true);
    else if (cmd.type === "reset") apply(new THREE.Vector3(...(viewMode === "2d" ? VIEWS.front : VIEWS.iso)), false);
    else if (cmd.type === "focus") apply(new THREE.Vector3(...VIEWS.iso), true, true);
    else if (cmd.type === "zoom") {
      const f = Number(cmd.arg) || 1;
      if ((camera as THREE.OrthographicCamera).isOrthographicCamera) { (camera as THREE.OrthographicCamera).zoom *= f; (camera as THREE.OrthographicCamera).updateProjectionMatrix(); }
      else if (controls) camera.position.sub(controls.target).multiplyScalar(1 / f).add(controls.target);
      controls?.update();
    }
  }, [cmd.nonce, camera, controls]); // eslint-disable-line react-hooks/exhaustive-deps
  return null;
}

function Clipper({ plane }: { plane: THREE.Plane | null }) {
  const gl = useThree((s) => s.gl);
  useEffect(() => {
    gl.clippingPlanes = plane ? [plane] : [];
    return () => { gl.clippingPlanes = []; };
  }, [gl, plane]);
  return null;
}

export function SceneContent({ onHover }: { onHover: (n: string | null) => void }) {
  const model = useSceneModel();
  const project = useStore((s) => s.project);
  const s = useStore();
  const field = useStore(currentField);
  const { viewMode, projection, slicePlane, axialPos, colorMode, rangeMode, rangeMin, rangeMax, opacity } = s;
  const twoD = viewMode === "2d";
  const plane: Exclude<typeof slicePlane, "none"> | "none" = twoD ? "xz" : slicePlane;
  const velocity = useStore((st) => (st.activeRunId ? st.fields[`${st.activeRunId}|velocity|${st.timeIndex}`] ?? null : null));
  const range = useMemo(() => effectiveRange(field, rangeMode, rangeMin, rangeMax), [field, rangeMode, rangeMin, rangeMax]);
  const sampler = useMemo(() => (model ? buildSampler(field, model.ctx) : null), [field, model]);
  const meshField = useStore((st) => (st.activeRunId ? st.fields[`${st.activeRunId}|mesh_quality|${st.timeIndex}`] ?? null : null));
  const showMeshOv = (s.showMesh || s.colorField === "mesh_quality") && !!meshField;
  const showFlow = s.showStreamlines && !!project && s.exploded < 0.01;

  useEffect(() => { if (showFlow && s.activeRunId) s.ensureField("velocity"); }, [showFlow, s.activeRunId, s.timeIndex]);
  useEffect(() => { if ((s.showMesh || s.colorField === "mesh_quality") && s.activeRunId) s.ensureField("mesh_quality"); }, [s.showMesh, s.colorField, s.activeRunId, s.timeIndex]); // eslint-disable-line react-hooks/exhaustive-deps

  const clipPlane = useMemo(() => {
    if (!model || plane === "none") return null;
    const L = model.ctx.tubeLength;
    const p = plane === "xz" ? new THREE.Plane(new THREE.Vector3(0, 1, 0), 0)
      : plane === "yz" ? new THREE.Plane(new THREE.Vector3(1, 0, 0), 0)
      : new THREE.Plane(new THREE.Vector3(0, 0, 1), -axialPos * L);
    return p;
  }, [model, plane, axialPos]);
  const worldClip = useMemo(() => (clipPlane && model ? clipPlane.clone().applyMatrix4(model.root) : null), [clipPlane, model]);

  if (!model || !project) return null;
  const halfWidth = field?.name === "temperature" ? model.ctx.heaterOuter : model.ctx.tubeOuterRadius;

  const pick = (c: any, e: any) => {
    const st = useStore.getState();
    if (st.probeMode && st.activeRunId) {
      const p = e.point.clone().applyMatrix4(model.root.clone().invert()); // world -> reactor frame
      st.doProbe(Math.hypot(p.x, p.y) * 1e3, p.z * 1e3);
      return;
    }
    if (st.measureMode) { const p = e.point.clone().applyMatrix4(model.root.clone().invert()); st.addMeasurePoint([p.x, p.y, p.z]); return; }
    st.selectComponent(c.id, e.shiftKey || e.ctrlKey || e.metaKey);
  };
  const slicePick = (pt: THREE.Vector3) => {
    const st = useStore.getState();
    if (st.measureMode) return st.addMeasurePoint([pt.x, pt.y, pt.z]);
    st.doProbe(Math.hypot(pt.x, pt.y) * 1e3, pt.z * 1e3);
  };

  const useOrtho = projection === "orthographic" || twoD;
  return (
    <>
      {useOrtho ? <OrthographicCamera makeDefault position={[0.8, -1.2, 0.8]} zoom={300} near={-50} far={50} up={[0, 0, 1]} />
        : <PerspectiveCamera makeDefault position={[0.9, -1.4, 0.9]} fov={32} near={0.01} far={30} up={[0, 0, 1]} />}
      <OrbitControls makeDefault enableDamping dampingFactor={0.12} enableRotate={!twoD} screenSpacePanning />
      <CameraRig model={model} />
      <Clipper plane={worldClip} />
      <color attach="background" args={["#0b1018"]} />
      <hemisphereLight args={["#bcd3ff", "#1a1f2a", 0.5]} />
      <directionalLight position={[2, -3, 4]} intensity={1.6} />
      <directionalLight position={[-3, 2, 1]} intensity={0.6} color="#9fc2ff" />
      <Environment resolution={512} frames={1}>
        <Lightformer form="rect" intensity={3} position={[0, -5, 3]} scale={[10, 4, 1]} target={[0, 0, 0]} />
        <Lightformer form="rect" intensity={1.5} position={[5, 3, 2]} scale={[6, 6, 1]} target={[0, 0, 0]} color="#8fb4ff" />
        <Lightformer form="ring" intensity={2} position={[-4, 0, 6]} scale={4} target={[0, 0, 0]} />
        <Lightformer form="rect" intensity={0.8} position={[0, 0, -5]} scale={[10, 10, 1]} target={[0, 0, 0]} color="#ffd9b0" />
      </Environment>
      {s.showGrid && <gridHelper args={[2, 40, "#3a4a63", "#202b3b"]} rotation={[Math.PI / 2, 0, 0]} />}
      {s.showAxes && <GizmoHelper alignment="bottom-left" margin={[70, 70]}><GizmoViewport axisColors={["#ff5c6c", "#5cd68a", "#5c9bff"]} labelColor="#0b1018" /></GizmoHelper>}

      <group matrixAutoUpdate={false} matrix={model.root}>
        {model.comps.map((c) => {
          if (!c.geometry || !c.visible || !visibleChain(c, model.byId)) return null;
          if (c.kind === "wafer" ? !s.showWafers : !s.showReactor && c.kind !== "boundary") return null;
          return (
            <ComponentMesh key={c.id} c={c} matrix={model.placed.get(c.id)!} projectId={project.id} field={field} range={range}
              sampler={sampler} ctx={model.ctx} colorMode={colorMode} opacity={twoD ? Math.min(opacity, 0.5) : opacity}
              clip={worldClip} onHover={onHover} onPick={pick} />
          );
        })}
        {sampler && plane !== "none" && s.exploded < 0.01 && !(twoD && !sampler) && (
          <FieldSlice plane={plane} axialPos={axialPos} sampler={sampler} range={range} ctx={model.ctx} halfWidth={halfWidth} onPick={slicePick} />
        )}
        {showFlow && velocity && <Flow field={velocity} ctx={model.ctx} particles={!twoD && !(typeof window !== "undefined" && window.location.search.includes("lowpower"))} />}
        {showFlow && velocity && ([["gas_inlet", "Inlet"], ["exhaust_port", "Outlet"]] as const).map(([id, text]) => {
          const m = model.placed.get(id);
          return m && <Html key={id} center position={new THREE.Vector3().setFromMatrixPosition(m)} className="flow-label" zIndexRange={[3, 0]}>{text}</Html>;
        })}
        {showMeshOv && meshField && <MeshOverlay mesh={meshField} filled={s.colorField === "mesh_quality"} />}
        <Tools />
      </group>
    </>
  );
}
