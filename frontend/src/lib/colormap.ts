// Continuous scientific colour scale: cold blue -> cyan -> green -> yellow -> orange -> hot red.
export const THERMAL_STOPS: [number, [number, number, number]][] = [
  [0.0, [24, 36, 255]],
  [0.18, [0, 140, 255]],
  [0.34, [0, 226, 230]],
  [0.5, [40, 224, 64]],
  [0.66, [250, 238, 0]],
  [0.82, [255, 140, 0]],
  [1.0, [232, 24, 24]],
];

export function colorAt(t: number): [number, number, number] {
  const x = Math.min(1, Math.max(0, Number.isFinite(t) ? t : 0));
  for (let i = 1; i < THERMAL_STOPS.length; i++) {
    const [t1, c1] = THERMAL_STOPS[i];
    if (x <= t1) {
      const [t0, c0] = THERMAL_STOPS[i - 1];
      const u = (x - t0) / (t1 - t0 || 1);
      return [c0[0] + (c1[0] - c0[0]) * u, c0[1] + (c1[1] - c0[1]) * u, c0[2] + (c1[2] - c0[2]) * u];
    }
  }
  return THERMAL_STOPS[THERMAL_STOPS.length - 1][1];
}

/** 0..1 float colour triple for three.js vertex colours */
export function colorFloat(t: number): [number, number, number] {
  const [r, g, b] = colorAt(t);
  return [r / 255, g / 255, b / 255];
}

export function cssGradient(direction = "to top"): string {
  return `linear-gradient(${direction}, ${THERMAL_STOPS.map(([t, c]) => `rgb(${c.join(",")}) ${(t * 100).toFixed(0)}%`).join(", ")})`;
}

export function plotlyColorscale(): [number, string][] {
  return THERMAL_STOPS.map(([t, c]) => [t, `rgb(${c.map(Math.round).join(",")})`]);
}

export interface Range {
  min: number;
  max: number;
}

export function normalise(v: number, r: Range): number {
  const span = r.max - r.min;
  return span > 0 ? (v - r.min) / span : 0.5;
}

export function niceTicks(r: Range, n = 5): number[] {
  const out: number[] = [];
  for (let i = 0; i < n; i++) out.push(r.min + ((r.max - r.min) * i) / (n - 1));
  return out;
}

export function formatValue(v: number | null | undefined, digits = 4): string {
  if (v === null || v === undefined || !Number.isFinite(v)) return "—";
  const a = Math.abs(v);
  if (a !== 0 && (a >= 1e5 || a < 1e-2)) return v.toExponential(2);
  return Number(v.toPrecision(digits)).toString();
}
