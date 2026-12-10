"use client";
import dynamic from "next/dynamic";
import { useEffect } from "react";
import { useStore } from "@/lib/store";
import { TopNav } from "@/components/layout/TopNav";
import { LeftPanel } from "@/components/left/LeftPanel";
import { RightPanel } from "@/components/right/RightPanel";
import { BottomCharts } from "@/components/charts/BottomCharts";
import { GeometryPage } from "@/components/pages/GeometryPage";
import { PhysicsPage } from "@/components/pages/PhysicsPage";
import { ResultsPage } from "@/components/pages/ResultsPage";
import { GraphsPage } from "@/components/pages/GraphsPage";
import { ReportPage } from "@/components/pages/ReportPage";
import { Notices } from "@/components/layout/Notices";

const Viewport = dynamic(() => import("@/components/viewport/Viewport"), { ssr: false, loading: () => <div className="viewport" /> });

export default function Home() {
  const init = useStore((s) => s.init);
  const ready = useStore((s) => s.ready);
  const project = useStore((s) => s.project);
  const tab = useStore((s) => s.tab);
  useEffect(() => { init(); }, [init]);
  if (!ready) return <div className="loading">Loading CVD Studio…</div>;
  return (
    <>
    <div className="desktop-only">
      <h1>CVD Studio needs a larger screen</h1>
      <p>The 3-D reactor view, process controls and charts need at least 900 px of width. Open it on a desktop or widen the window.</p>
      <p>Made by Venkat Pranav, Santhosh and Sachin</p>
    </div>
    <div className="shell" data-testid="app">
      <TopNav />
      {project && <LeftPanel />}
      {project && tab === "simulation" && (<><Viewport /><RightPanel /><BottomCharts /></>)}
      {project && tab === "geometry" && <GeometryPage />}
      {project && tab === "physics" && <PhysicsPage />}
      {project && tab === "results" && <ResultsPage />}
      {project && tab === "graphs" && <GraphsPage />}
      {project && tab === "report" && <ReportPage />}
      {!project && <div className="panel" style={{ gridColumn: "1 / -1" }}>No project loaded. The backend did not answer: start it with uvicorn cvdstudio.api:app, then reload this page.</div>}
      <Notices />
      <footer className="app-footer">CVD Studio · Made by Venkat Pranav, Santhosh and Sachin</footer>
    </div>
    </>
  );
}
