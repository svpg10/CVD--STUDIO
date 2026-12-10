"use client";
import type * as THREE from "three";
import { useStore } from "@/lib/store";
import { Icon } from "@/components/ui/Icon";

function Btn({ on, onClick, children, title, id }: { on?: boolean; onClick: () => void; children: React.ReactNode; title?: string; id?: string }) {
  return <button className={`vbtn${on ? " on" : ""}`} onClick={onClick} title={title} data-testid={id}>{children}</button>;
}

export function ViewportToolbar() {
  const s = useStore();
  const comps = s.project?.assembly.components ?? [];
  const anySelected = comps.some((c) => c.selected);
  const anyHidden = comps.some((c) => !c.visible);
  const shot = () => {
    const gl = (window as any).__cvdGL as THREE.WebGLRenderer | undefined;
    if (!gl) return;
    const a = document.createElement("a");
    a.href = gl.domElement.toDataURL("image/png");
    a.download = "cvd-studio-view.png";
    a.click();
  };
  return (
    <>
      <div className="vtb vtb-top" data-testid="viewport-toolbar">
        <div className="vgroup">
          <Btn onClick={() => s.camera("view", "iso")} title="Isometric view"><Icon name="box" /></Btn>
          <Btn onClick={() => s.camera("zoom", 1.25)} title="Zoom in"><Icon name="zoomIn" /></Btn>
          <Btn onClick={() => s.camera("zoom", 0.8)} title="Zoom out"><Icon name="zoomOut" /></Btn>
          <Btn onClick={() => s.camera("fit")} title="Fit all"><Icon name="fit" /></Btn>
          <Btn onClick={() => s.camera("reset")} title="Reset camera"><Icon name="restart" /></Btn>
        </div>
        <div className="vgroup">
          <Btn id="probe-tool" on={s.probeMode} onClick={() => s.set({ probeMode: !s.probeMode, measureMode: false })} title="Probe: click a wafer or slice to read values"><Icon name="crosshair" /></Btn>
          <Btn id="measure-tool" on={s.measureMode} onClick={() => s.set({ measureMode: !s.measureMode, probeMode: false })} title="Measure: click two points"><Icon name="ruler" /></Btn>
          {s.measurements.length > 0 && <Btn onClick={s.clearMeasurements} title="Clear measurements"><Icon name="x" /></Btn>}
          <Btn onClick={shot} title="Save view as PNG"><Icon name="camera" /></Btn>
        </div>
      </div>
      {(anySelected || anyHidden) && (
        <div className="vtb vtb-sel">
          <div className="vgroup">
            {anySelected && <Btn onClick={() => s.camera("focus")} title="Focus selection">Focus</Btn>}
            {anySelected && <Btn id="hide-sel" onClick={s.hideSelection} title="Hide selected">Hide</Btn>}
            {anySelected && <Btn id="isolate-sel" onClick={s.isolateSelection} title="Isolate selected">Isolate</Btn>}
            <Btn id="show-all" onClick={s.showAll} title="Show all">Show all</Btn>
          </div>
        </div>
      )}
      <div className="vtb vtb-right">
        <div className="vgroup">
          <Btn id="mode-3d" on={s.viewMode === "3d"} onClick={() => s.set({ viewMode: "3d" })}>3D</Btn>
          <Btn id="mode-2d" on={s.viewMode === "2d"} onClick={() => s.set({ viewMode: "2d" })}>2D</Btn>
        </div>
        <select className="vselect" aria-label="Camera view" value="" onChange={(e) => { if (e.target.value) s.camera("view", e.target.value); }}>
          <option value="">View</option><option value="iso">Isometric</option><option value="front">Front</option><option value="right">Right</option><option value="top">Top</option>
        </select>
        <select className="vselect" aria-label="Projection" value={s.projection} onChange={(e) => s.set({ projection: e.target.value as any })}>
          <option value="perspective">Perspective</option><option value="orthographic">Orthographic</option>
        </select>
      </div>
      <div className="vtb vtb-bottom">
        <label className="vctl">Section
          <select data-testid="slice-plane" value={s.slicePlane} onChange={(e) => s.set({ slicePlane: e.target.value as any })} disabled={s.viewMode === "2d"}>
            <option value="none">None</option><option value="xz">Half X–Z</option><option value="yz">Half Y–Z</option><option value="axial">Axial cut</option>
          </select>
        </label>
        {s.slicePlane === "axial" && s.viewMode === "3d" && (
          <label className="vctl">Axial<input type="range" min={0} max={1} step={0.005} value={s.axialPos} onChange={(e) => s.set({ axialPos: +e.target.value })} /></label>
        )}
        <label className="vctl">Explode<input data-testid="explode" type="range" min={0} max={1} step={0.01} value={s.exploded} onChange={(e) => s.set({ exploded: +e.target.value })} /></label>
        <label className="vctl">Opacity<input type="range" min={0.1} max={1} step={0.01} value={s.opacity} onChange={(e) => s.set({ opacity: +e.target.value })} /></label>
        <label className="vchk"><input type="checkbox" checked={s.showReactor} onChange={(e) => s.set({ showReactor: e.target.checked })} />Reactor</label>
        <label className="vchk"><input type="checkbox" checked={s.showWafers} onChange={(e) => s.set({ showWafers: e.target.checked })} />Wafers</label>
        <label className="vchk"><input type="checkbox" checked={s.showStreamlines} onChange={(e) => s.set({ showStreamlines: e.target.checked })} />Flow</label>
        <label className="vchk"><input type="checkbox" checked={s.showAxes} onChange={(e) => s.set({ showAxes: e.target.checked })} />Axes</label>
        <label className="vchk"><input type="checkbox" checked={s.showGrid} onChange={(e) => s.set({ showGrid: e.target.checked })} />Grid</label>
        <label className="vctl">Colour
          <select data-testid="color-mode" value={s.colorMode} onChange={(e) => s.set({ colorMode: e.target.value as any })}>
            <option value="field">Field</option><option value="material">Material</option>
          </select>
        </label>
      </div>
    </>
  );
}
