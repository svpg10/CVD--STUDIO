"use client";
import { useEffect, useState } from "react";
import { useStore } from "@/lib/store";
import { api } from "@/lib/api";

export function ReportPage() {
  const { project, activeRunId, summary } = useStore();
  const [html, setHtml] = useState<string | null>(null);
  const [err, setErr] = useState("");
  useEffect(() => {
    setHtml(null); setErr("");
    if (!project || !activeRunId || !summary) return;
    fetch(api.reportUrl(project.id, activeRunId, "html")).then(async (r) => { if (!r.ok) throw new Error(await r.text()); setHtml(await r.text()); }).catch((e) => setErr(String(e)));
  }, [project?.id, activeRunId, summary]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!project) return null;
  return (
    <div className="page" data-testid="page-report">
      <div className="panel wide">
        <h3>Report</h3>
        {!summary || !activeRunId ? <div className="note">Run a simulation first — reports are generated from the stored run (inputs, assumptions, results, diagnostics, plots).</div> : (
          <div style={{ display: "flex", gap: 8 }}>
            {["html", "pdf", "md", "json"].map((f) => <a key={f} className="btn" data-testid={`report-${f}`} href={api.reportUrl(project.id, activeRunId, f)} download>Download .{f}</a>)}
          </div>)}
        {err && <div className="stale">{err}</div>}
      </div>
      {html && <div className="panel wide"><iframe className="report-frame" data-testid="report-preview" title="report" srcDoc={html} /></div>}
    </div>
  );
}
