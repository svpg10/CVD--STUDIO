"use client";
import { useEffect, useRef } from "react";

export const DARK = {
  paper_bgcolor: "rgba(0,0,0,0)", plot_bgcolor: "rgba(0,0,0,0)",
  font: { color: "#cdd8ea", size: 11, family: "Inter, system-ui, sans-serif" },
};
export const axisStyle = { gridcolor: "#1f2b40", zerolinecolor: "#2a3a55", linecolor: "#2a3a55", tickcolor: "#2a3a55" };

export function Plot({ data, layout, testId, onClick }: { data: any[]; layout?: any; testId?: string; onClick?: (e: any) => void }) {
  const ref = useRef<HTMLDivElement>(null);
  const plotly = useRef<any>(null);
  useEffect(() => {
    let alive = true;
    (async () => {
      if (!plotly.current) plotly.current = (await import("plotly.js-dist-min")).default;
      if (!alive || !ref.current) return;
      const lay = { ...DARK, margin: { l: 48, r: 12, t: 8, b: 38 }, autosize: true, ...layout };
      await plotly.current.react(ref.current, data, lay, { responsive: true, displaylogo: false, displayModeBar: false });
      if (onClick && ref.current) { (ref.current as any).removeAllListeners?.("plotly_click"); (ref.current as any).on?.("plotly_click", onClick); }
      if (ref.current) ref.current.setAttribute("data-rendered", "1");
    })();
    return () => { alive = false; };
  }, [data, layout, onClick]);
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const ro = new ResizeObserver(() => plotly.current?.Plots?.resize(el));
    ro.observe(el);
    return () => { ro.disconnect(); if (plotly.current) try { plotly.current.purge(el); } catch { /* ignore */ } };
  }, []);
  return <div ref={ref} data-testid={testId} style={{ position: "absolute", inset: 0 }} />;
}

export function PlotPanel({ title, children, actions, className, testId }: { title: string; children: React.ReactNode; actions?: React.ReactNode; className?: string; testId?: string }) {
  return (
    <div className={`panel plot-panel ${className ?? ""}`} data-testid={testId}>
      <div className="plot-head"><h3>{title}</h3>{actions}</div>
      <div className="plot-body">{children}</div>
    </div>
  );
}

export const Empty = ({ msg = "Run a simulation to see results." }: { msg?: string }) => <div className="empty">{msg}</div>;
