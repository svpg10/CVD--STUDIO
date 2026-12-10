"use client";
import { ThicknessPanel } from "./ThicknessPanel";
import { RadialPanel } from "./RadialPanel";
import { GrowthPanel } from "./GrowthPanel";
import { TempSlicePanel } from "./TempSlicePanel";
import { ConvergencePanel } from "./ConvergencePanel";
import { ProbePanel } from "./ProbePanel";
import { SweepPanel } from "./SweepPanel";

export function BottomCharts() {
  return (
    <div className="bottom" data-testid="bottom-charts">
      <ThicknessPanel />
      <RadialPanel />
      <GrowthPanel />
      <TempSlicePanel />
      <ConvergencePanel />
      <ProbePanel />
      <SweepPanel />
    </div>
  );
}
