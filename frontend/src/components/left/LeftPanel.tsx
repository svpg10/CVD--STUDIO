"use client";
import { useMemo, useState } from "react";
import { useStore, type LeftTab } from "@/lib/store";
import { ModelTree } from "./ModelTree";
import { MaterialsPanel } from "./MaterialsPanel";
import { PhysicsQuick } from "./PhysicsQuick";
import { DisplayOptions } from "./DisplayOptions";

export function LeftPanel() {
  const { leftTab, set } = useStore();
  const tabs: [LeftTab, string][] = [["model", "Model"], ["materials", "Materials"], ["physics", "Physics"]];
  return (
    <div className="left" data-testid="left-panel">
      <div className="panel tree-wrap">
        <div className="subtabs">
          {tabs.map(([k, l]) => <button key={k} data-testid={`left-${k}`} className={`subtab${leftTab === k ? " active" : ""}`} onClick={() => set({ leftTab: k })}>{l}</button>)}
        </div>
        {leftTab === "model" && <ModelTree />}
        {leftTab === "materials" && <MaterialsPanel />}
        {leftTab === "physics" && <PhysicsQuick />}
      </div>
      <DisplayOptions />
    </div>
  );
}
