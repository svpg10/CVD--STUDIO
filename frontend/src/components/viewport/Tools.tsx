"use client";
import * as THREE from "three";
import { Html, Line } from "@react-three/drei";
import { useStore } from "@/lib/store";

export function Tools() {
  const measurements = useStore((s) => s.measurements);
  const pending = useStore((s) => s.pendingMeasure);
  const probeAt = useStore((s) => s.probeAt);
  const measureMode = useStore((s) => s.measureMode);
  const probeMode = useStore((s) => s.probeMode);
  const dot = (p: [number, number, number], color: string, key: string) => (
    <mesh key={key} position={p} renderOrder={10}>
      <sphereGeometry args={[0.004, 12, 12]} />
      <meshBasicMaterial color={color} depthTest={false} toneMapped={false} />
    </mesh>
  );
  return (
    <group>
      {measurements.map((m, i) => {
        const d = new THREE.Vector3(...m.a).distanceTo(new THREE.Vector3(...m.b)) * 1e3;
        const mid = [(m.a[0] + m.b[0]) / 2, (m.a[1] + m.b[1]) / 2, (m.a[2] + m.b[2]) / 2] as [number, number, number];
        return (
          <group key={i}>
            <Line points={[m.a, m.b]} color="#ffd166" lineWidth={2} depthTest={false} renderOrder={10} />
            {dot(m.a, "#ffd166", "a")}{dot(m.b, "#ffd166", "b")}
            <Html position={mid} center zIndexRange={[20, 10]}>
              <div className="meas-label">{d.toFixed(d < 10 ? 2 : 1)} mm</div>
            </Html>
          </group>
        );
      })}
      {pending && dot(pending, "#ffd166", "p")}
      {probeAt && (probeMode || true) && (
        <mesh position={[probeAt.r_mm * 1e-3, 0.0005, probeAt.z_mm * 1e-3]} renderOrder={10}>
          <sphereGeometry args={[0.0045, 16, 16]} />
          <meshBasicMaterial color="#ffffff" depthTest={false} toneMapped={false} />
        </mesh>
      )}
      {measureMode && null}
    </group>
  );
}
