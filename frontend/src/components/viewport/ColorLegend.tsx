"use client";
import { useStore, currentField } from "@/lib/store";
import { cssGradient, formatValue, niceTicks } from "@/lib/colormap";
import { effectiveRange } from "@/lib/fieldSampling";

export function ColorLegend() {
  const field = useStore(currentField);
  const { rangeMode, rangeMin, rangeMax } = useStore();
  if (!field) return null;
  const r = effectiveRange(field, rangeMode, rangeMin, rangeMax);
  return (
    <div className="legend" data-testid="legend">
      <div className="legend-title">{field.label}<span> [{field.unit}]</span></div>
      <div className="legend-body">
        <div className="legend-bar" style={{ background: cssGradient("to top") }} />
        <div className="legend-ticks">
          {niceTicks(r, 6).reverse().map((t, i) => <div key={i}>{formatValue(t, 4)}</div>)}
        </div>
      </div>
      <div className="legend-note">t = {field.time_s.toFixed(1)} s{field.name === "temperature" ? " · wall/heater = setpoint BC" : ""}</div>
    </div>
  );
}
