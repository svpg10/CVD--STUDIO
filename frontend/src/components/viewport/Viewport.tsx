"use client";
import { Canvas } from "@react-three/fiber";
import { useEffect, useMemo, useState } from "react";
import * as THREE from "three";
import { useStore, currentField } from "@/lib/store";
import { SceneContent } from "./SceneContent";
import { ColorLegend } from "./ColorLegend";
import { ViewportToolbar } from "./ViewportToolbar";

export default function Viewport() {
  const [hover, setHover] = useState<string | null>(null);
  const lowPower = typeof window !== "undefined" && new URLSearchParams(window.location.search).has("lowpower");
  const project = useStore((s) => s.project);
  const viewMode = useStore((s) => s.viewMode);
  const field = useStore(currentField);
  const camera = useStore((s) => s.camera);
  const allComps = useStore((s) => s.project?.assembly.components);
  const selected = useMemo(() => (allComps ?? []).filter((c) => c.selected), [allComps]);
  useEffect(() => { if (project) camera("fit"); }, [project?.id, project?.assembly.orientation]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { camera(viewMode === "2d" ? "view" : "fit", viewMode === "2d" ? "front" : undefined); }, [viewMode]); // eslint-disable-line react-hooks/exhaustive-deps

  return (
    <div className="viewport" data-testid="viewport">
      <Canvas
        dpr={lowPower ? 1 : [1.5, 2]} // supersample 1x screens so edges and thin lines stay smooth
        frameloop={lowPower ? "demand" : "always"}
        gl={{ antialias: true, preserveDrawingBuffer: true, toneMapping: THREE.ACESFilmicToneMapping, localClippingEnabled: false }}
        onPointerMissed={() => useStore.getState().clearSelection()}
        onCreated={({ gl }) => { gl.toneMappingExposure = 1.05; (window as any).__cvdGL = gl; }}
      >
        <SceneContent onHover={setHover} />
      </Canvas>
      <ViewportToolbar />
      <div className="vp-badge" data-testid="solution-class" title={field ? field.solution_class : undefined}>
        {viewMode === "2d" ? "2D axisymmetric (r,z) section" : "3D view of axisymmetric reduced-order solution"}
        {!field && <span className="vp-sub">No results yet. Run a simulation to colour the fields</span>}
      </div>
      {hover && <div className="vp-hover">{hover}</div>}
      {selected.length > 0 && (
        <div className="vp-selection" data-testid="selection-info">
          {selected.length === 1 ? `Selected: ${selected[0].name}` : `${selected.length} selected`}
        </div>
      )}
      <ColorLegend />
    </div>
  );
}
