"use client";
import { useStore } from "@/lib/store";
import { Icon } from "@/components/ui/Icon";

export function SimControls() {
  const { runStatus, runAction, startRun, speed, set, summary, timeIndex, setTime, playing } = useStore();
  const state = runStatus?.state;
  const busy = state === "running" || state === "queued" || state === "paused";
  const n = (summary?.meta.n_steps ?? 0) + 1;
  const pct = Math.round((runStatus?.fraction ?? 0) * 100);
  return (
    <div className="panel" data-testid="sim-controls">
      <h3>Simulation controls</h3>
      <div className="ctrl">
        <button className="btn primary" data-testid="run" disabled={busy} onClick={() => startRun()}><Icon name="play" />Run</button>
        {state === "paused"
          ? <button className="btn" data-testid="resume" onClick={() => runAction("resume")}><Icon name="play" />Resume</button>
          : <button className="btn" data-testid="pause" disabled={state !== "running"} onClick={() => runAction("pause")}><Icon name="pause" />Pause</button>}
        <button className="btn" data-testid="stop" disabled={!busy} onClick={() => runAction("cancel")}><Icon name="stop" />Stop</button>
        <button className="btn" data-testid="restart" disabled={busy || !runStatus?.has_checkpoint} title="Restart from the last checkpoint" onClick={() => runAction("restart")}><Icon name="restart" />Restart</button>
      </div>
      {runStatus && (
        <>
          <div className="progress" title={`${pct}%`}><div style={{ width: `${pct}%` }} /></div>
          <div className="note" data-testid="run-state">{state}{busy || state === "failed" ? ` — ${pct}% ${runStatus.message ?? ""}` : state === "completed" ? " — results loaded" : ""}</div>
        </>
      )}
      <div className="row"><span>Playback speed</span>
        <span style={{ display: "flex", alignItems: "center", gap: 8 }}>
          <input type="range" min={0.25} max={4} step={0.25} value={speed} onChange={(e) => set({ speed: +e.target.value })} />
          <span className="pill">{speed}x</span></span></div>
      {n > 1 && (
        <div className="row">
          <button className="btn small" data-testid="play" aria-label={playing ? "Pause playback" : "Play"} onClick={() => set({ playing: !playing, ...(timeIndex >= n - 1 ? { timeIndex: 0 } : {}) })}><Icon name={playing ? "pause" : "play"} /></button>
          <input type="range" data-testid="time-slider" style={{ flex: 1 }} min={0} max={n - 1} step={1} value={Math.max(0, timeIndex)} onChange={(e) => { set({ playing: false }); setTime(+e.target.value); }} />
          <span className="note" style={{ minWidth: 56, textAlign: "right" }}>{summary ? `${((Math.max(0, timeIndex) / (n - 1)) * summary.summary.simulation_time_s).toFixed(0)} s` : ""}</span>
        </div>
      )}
    </div>
  );
}
