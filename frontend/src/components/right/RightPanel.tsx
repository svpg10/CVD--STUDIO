"use client";
import { ProcessParams } from "./ProcessParams";
import { SimControls } from "./SimControls";
import { ResultsSummary } from "./ResultsSummary";

export function RightPanel() {
  return (
    <div className="right" data-testid="right-panel">
      <ProcessParams />
      <SimControls />
      <ResultsSummary />
    </div>
  );
}
