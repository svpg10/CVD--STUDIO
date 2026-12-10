"use client";
import { useMemo, useState } from "react";
import { useStore } from "@/lib/store";
import type { Component } from "@/lib/types";
import { Icon } from "@/components/ui/Icon";

const LABELS: Record<string, string> = {
  reactor: "LPCVD Reactor", furnace: "Heater (Furnace)", heaters: "Heater Zones", process_chamber: "Process Chamber", wafer_boat: "Boat & Supports",
  wafer_stack: "Wafer Stack", gas_distribution: "Inlet (Precursor + Carrier)", boundaries: "Boundary Conditions",
};
const label = (c: Component) => (c.kind === "wafer" && c.index !== null ? `Wafer ${c.index}` : LABELS[c.id] ?? c.name);

export function ModelTree() {
  const comps = useStore((s) => s.project!.assembly.components);
  const { selectComponent, selectWafers, toggleVisible, library, project, newProject } = useStore();
  const [collapsed, setCollapsed] = useState<Record<string, boolean>>({ furnace: true, boundaries: true, gas_distribution: true, heaters: true, process_chamber: true, wafer_boat: true });
  const kids = useMemo(() => {
    const m = new Map<string | null, Component[]>();
    for (const c of comps) { const a = m.get(c.parent_id) ?? []; a.push(c); m.set(c.parent_id, a); }
    return m;
  }, [comps]);
  const descendants = (id: string): string[] => (kids.get(id) ?? []).flatMap((k) => [k.id, ...descendants(k.id)]);
  const root = kids.get(null)?.[0];
  const current = library?.reactors.find((r) => r.orientation === project?.reactor.orientation && r.n_wafers === project?.reactor.n_wafers)?.id ?? "";

  const Row = ({ c, depth }: { c: Component; depth: number }) => {
    const ch = kids.get(c.id) ?? [];
    const open = !collapsed[c.id];
    const isWafer = c.kind === "wafer";
    return (
      <>
        <div className={`trow${c.selected ? " sel" : ""}${c.visible ? "" : " hidden"}`} style={{ paddingLeft: 6 + depth * 14 }} data-testid={`node-${c.id}`}
          onClick={(e) => {
            if (c.geometry === null && ch.length) {
              const leaves = descendants(c.id).filter((i) => comps.find((x) => x.id === i)?.geometry);
              selectWafers(leaves);
            } else selectComponent(c.id, e.shiftKey || e.ctrlKey || e.metaKey);
          }}
          onDoubleClick={() => useStore.getState().camera("focus")}>
          <span className="twist" onClick={(e) => { e.stopPropagation(); if (ch.length) setCollapsed({ ...collapsed, [c.id]: open }); }}>{ch.length ? <Icon name={open ? "chevronDown" : "chevronRight"} size={12} /> : null}</span>
          {isWafer ? <span className="radio" /> : <span className={ch.length ? "node-mark group" : "node-mark"} />}
          <span style={{ flex: 1, overflow: "hidden", textOverflow: "ellipsis" }}>{label(c)}</span>
          <span className="eye" role="button" aria-label="Toggle visibility" title="Toggle visibility" data-testid={`eye-${c.id}`} onClick={(e) => { e.stopPropagation(); toggleVisible(c.id); }}><Icon name={c.visible ? "eye" : "eyeOff"} size={14} /></span>
        </div>
        {open && ch.map((k) => <Row key={k.id} c={k} depth={depth + 1} />)}
      </>
    );
  };

  return (
    <>
      <div className="row" style={{ margin: "0 0 6px" }}>
        <select style={{ width: "100%" }} data-testid="reactor-select" value={current} onChange={(e) => e.target.value && e.target.value !== current && newProject(e.target.value)}>
          {!current && <option value="">{project?.name} (custom)</option>}
          {library?.reactors.map((r) => <option key={r.id} value={r.id}>{r.title}</option>)}
        </select>
      </div>
      <div className="tree" data-testid="model-tree">{root && <Row c={root} depth={0} />}</div>
      <div className="row" style={{ margin: "6px 0 0" }}>
        <button className="btn small" onClick={() => useStore.getState().clearSelection()}>Clear selection</button>
        <button className="btn small" data-testid="select-all-wafers" onClick={() => selectWafers(comps.filter((c) => c.kind === "wafer").map((c) => c.id))}>All wafers</button>
      </div>
    </>
  );
}
