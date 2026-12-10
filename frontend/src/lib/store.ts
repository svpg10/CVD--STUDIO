"use client";
import { create } from "zustand";
import { api } from "./api";
import type { Component, FieldName, FieldPayload, ProbeResult, Project, RunStatus, RunSummaryPayload } from "./types";

export type TopTab = "simulation" | "geometry" | "physics" | "results" | "graphs" | "report";
export type LeftTab = "model" | "materials" | "physics";
export type SlicePlane = "none" | "xz" | "yz" | "axial";
export type CameraCmd = { type: "view" | "fit" | "focus" | "reset" | "zoom"; arg?: string | number; nonce: number };

export interface Measurement {
  a: [number, number, number];
  b: [number, number, number];
}

interface State {
  ready: boolean;
  error: string | null;
  notice: string | null;
  library: { reactors: any[]; component_templates: any[] } | null;
  materialsDb: any | null;
  project: Project | null;
  runs: any[];
  activeRunId: string | null; // run whose results are displayed
  liveRunId: string | null; // run currently being solved / controlled
  runStatus: RunStatus | null;
  summary: RunSummaryPayload | null;
  plots: any | null;
  fields: Record<string, FieldPayload>;
  stale: boolean;
  // ui
  tab: TopTab;
  leftTab: LeftTab;
  viewMode: "3d" | "2d";
  projection: "perspective" | "orthographic";
  colorField: FieldName;
  colorMode: "field" | "material";
  rangeMode: "auto" | "manual";
  rangeMin: number;
  rangeMax: number;
  opacity: number;
  showReactor: boolean;
  showWafers: boolean;
  showStreamlines: boolean;
  showMesh: boolean;
  showAxes: boolean;
  showGrid: boolean;
  slicePlane: SlicePlane;
  axialPos: number; // 0..1 along tube
  exploded: number; // 0..1
  measureMode: boolean;
  probeMode: boolean;
  measurements: Measurement[];
  pendingMeasure: [number, number, number] | null;
  probeAt: { r_mm: number; z_mm: number } | null;
  probeResult: ProbeResult | null;
  timeIndex: number;
  playing: boolean;
  speed: number;
  compareWafers: number[];
  thicknessFace: "front" | "back";
  cameraCmd: CameraCmd;

  // actions
  init: () => Promise<void>;
  loadProject: (id: string) => Promise<void>;
  newProject: (libraryId: string, name?: string) => Promise<void>;
  setTab: (t: TopTab) => void;
  set: (p: Partial<State>) => void;
  patchConfig: (patch: Record<string, any>, markStale?: boolean) => Promise<void>;
  patchProcessLocal: (patch: Record<string, any>) => void;
  setReactor: (spec: Record<string, any>) => Promise<void>;
  selectComponent: (id: string, additive?: boolean) => void;
  selectWafers: (ids: string[]) => void;
  clearSelection: () => void;
  toggleVisible: (id: string, v?: boolean) => void;
  isolateSelection: () => void;
  hideSelection: () => void;
  showAll: () => void;
  focusSelection: () => void;
  camera: (type: CameraCmd["type"], arg?: string | number) => void;
  startRun: (opts?: { sweep?: boolean }) => Promise<void>;
  runAction: (a: "cancel" | "pause" | "resume" | "restart") => Promise<void>;
  loadRun: (rid: string) => Promise<void>;
  refreshRuns: () => Promise<void>;
  ensureField: (name?: FieldName) => Promise<void>;
  setField: (name: FieldName) => void;
  setTime: (i: number) => void;
  doProbe: (r_mm: number, z_mm: number) => Promise<void>;
  addMeasurePoint: (p: [number, number, number]) => void;
  clearMeasurements: () => void;
  dismissNotice: () => void;
}

let pollTimer: ReturnType<typeof setTimeout> | null = null;
let patchTimer: ReturnType<typeof setTimeout> | null = null;
let playTimer: ReturnType<typeof setInterval> | null = null;
let compSyncTimer: ReturnType<typeof setTimeout> | null = null;
let compSyncQueue: Map<string, { id: string; visible?: boolean; selected?: boolean }> = new Map();

const fieldKey = (rid: string, name: string, t: number) => `${rid}|${name}|${t}`;

export const useStore = create<State>((set, get) => {
  const errMsg = (e: unknown) => (e instanceof Error ? e.message : String(e));
  const flushComponents = () => {
    if (compSyncTimer) clearTimeout(compSyncTimer);
    compSyncTimer = setTimeout(async () => {
      const p = get().project;
      if (!p || compSyncQueue.size === 0) return;
      const updates = Array.from(compSyncQueue.values());
      compSyncQueue = new Map();
      try {
        await api.setComponentState(p.id, updates);
      } catch (e) {
        set({ error: errMsg(e) });
      }
    }, 250);
  };
  const updateComponents = (fn: (c: Component) => Component | null) => {
    const p = get().project;
    if (!p) return;
    const comps = p.assembly.components.map((c) => {
      const n = fn(c);
      if (!n) return c;
      if (n.visible !== c.visible || n.selected !== c.selected) {
        const q = compSyncQueue.get(c.id) ?? { id: c.id };
        compSyncQueue.set(c.id, { ...q, visible: n.visible, selected: n.selected });
      }
      return n;
    });
    set({ project: { ...p, assembly: { ...p.assembly, components: comps } } });
    flushComponents();
  };
  const pollRun = (rid: string) => {
    if (pollTimer) clearTimeout(pollTimer);
    const tick = async () => {
      const p = get().project;
      if (!p) return;
      try {
        const { status } = await api.runStatus(p.id, rid);
        set({ runStatus: status });
        if (status.state === "running" || status.state === "queued" || status.state === "paused") {
          pollTimer = setTimeout(tick, 400);
          return;
        }
        await get().refreshRuns();
        if (status.state === "completed") {
          await get().loadRun(rid);
        } else if (status.state === "failed") {
          set({ error: `Run failed: ${status.message ?? "unknown error"}` });
        }
      } catch (e) {
        set({ error: errMsg(e) });
      }
    };
    pollTimer = setTimeout(tick, 150);
  };

  return {
    ready: false,
    error: null,
    notice: null,
    library: null,
    materialsDb: null,
    project: null,
    runs: [],
    activeRunId: null,
    liveRunId: null,
    runStatus: null,
    summary: null,
    plots: null,
    fields: {},
    stale: false,
    tab: "simulation",
    leftTab: "model",
    viewMode: "3d",
    projection: "perspective",
    colorField: "film_thickness",
    colorMode: "field",
    rangeMode: "auto",
    rangeMin: 0,
    rangeMax: 1,
    opacity: 1,
    showReactor: true,
    showWafers: true,
    showStreamlines: true,
    showMesh: false,
    showAxes: true,
    showGrid: false,
    slicePlane: "xz",
    axialPos: 0.5,
    exploded: 0,
    measureMode: false,
    probeMode: false,
    measurements: [],
    pendingMeasure: null,
    probeAt: null,
    probeResult: null,
    timeIndex: -1,
    playing: false,
    speed: 1,
    compareWafers: [],
    thicknessFace: "front",
    cameraCmd: { type: "fit", nonce: 0 },

    set: (p) => set(p),
    dismissNotice: () => set({ notice: null, error: null }),
    setTab: (t) => set({ tab: t }),

    init: async () => {
      try {
        await api.health();
        const [library, materialsDb, lst] = await Promise.all([api.library(), api.materials(), api.listProjects()]);
        set({ library, materialsDb });
        const existing = lst.projects.filter((p: any) => !p.error);
        const want = typeof window !== "undefined" ? new URLSearchParams(window.location.search).get("project") : null;
        if (want && existing.some((p: any) => p.id === want)) {
          await get().loadProject(want);
        } else if (existing.length) {
          await get().loadProject(existing[existing.length - 1].id);
        } else {
          await get().newProject("vertical_lpcvd_6", "LPCVD Reactor");
        }
        set({ ready: true });
      } catch (e) {
        set({ error: `Backend unreachable: ${errMsg(e)}`, ready: true });
      }
    },

    loadProject: async (id) => {
      const project = await api.getProject(id);
      const { runs } = await api.runs(id);
      set({
        project, runs: runs, activeRunId: null, liveRunId: null, summary: null, plots: null, fields: {}, runStatus: null,
        stale: false, probeAt: null, probeResult: null, timeIndex: -1, measurements: [], compareWafers: [],
      });
      const done = [...runs].reverse().find((r: any) => r.status === "completed");
      const live = [...runs].reverse().find((r: any) => ["running", "queued", "paused"].includes(r.status));
      if (live) {
        set({ liveRunId: live.id });
        pollRun(live.id);
      } else if (done) {
        await get().loadRun(done.id);
      }
    },

    newProject: async (libraryId, name) => {
      const p = await api.newProject(libraryId, name);
      await get().loadProject(p.id);
      get().camera("reset");
    },

    patchConfig: async (patch, markStale = true) => {
      const p = get().project;
      if (!p) return;
      try {
        const upd = await api.patchConfig(p.id, patch);
        set({ project: { ...get().project!, ...upd, assembly: get().project!.assembly }, ...(markStale && get().summary ? { stale: true } : {}) });
      } catch (e) {
        set({ error: errMsg(e) });
        const fresh = await api.getProject(p.id);
        set({ project: fresh });
      }
    },

    patchProcessLocal: (patch) => {
      const p = get().project;
      if (!p) return;
      set({ project: { ...p, process: { ...p.process, ...patch } }, ...(get().summary ? { stale: true } : {}) });
      if (patchTimer) clearTimeout(patchTimer);
      patchTimer = setTimeout(() => get().patchConfig({ process: patch }, false), 350);
    },

    setReactor: async (spec) => {
      const p = get().project;
      if (!p) return;
      try {
        const upd = await api.putReactor(p.id, spec);
        set({ project: upd, ...(get().summary ? { stale: true } : {}) });
      } catch (e) {
        set({ error: errMsg(e) });
      }
    },

    selectComponent: (id, additive = false) => {
      updateComponents((c) => {
        const target = c.id === id;
        if (additive) return target ? { ...c, selected: !c.selected } : c;
        return { ...c, selected: target };
      });
    },
    selectWafers: (ids) => updateComponents((c) => ({ ...c, selected: ids.includes(c.id) })),
    clearSelection: () => updateComponents((c) => (c.selected ? { ...c, selected: false } : c)),
    toggleVisible: (id, v) => {
      const comps = get().project?.assembly.components ?? [];
      const kids = new Set<string>([id]);
      let grew = true;
      while (grew) {
        grew = false;
        for (const c of comps) if (c.parent_id && kids.has(c.parent_id) && !kids.has(c.id)) { kids.add(c.id); grew = true; }
      }
      const target = v ?? !(comps.find((c) => c.id === id)?.visible ?? true);
      updateComponents((c) => (kids.has(c.id) ? { ...c, visible: target } : c));
    },
    isolateSelection: () => {
      const comps = get().project?.assembly.components ?? [];
      const sel = comps.filter((c) => c.selected).map((c) => c.id);
      if (!sel.length) return;
      const keep = new Set<string>(sel);
      const byId = new Map(comps.map((c) => [c.id, c]));
      for (const id of sel) { let cur = byId.get(id); while (cur?.parent_id) { keep.add(cur.parent_id); cur = byId.get(cur.parent_id); } }
      let grew = true;
      while (grew) { grew = false; for (const c of comps) if (c.parent_id && keep.has(c.parent_id) && sel.includes(c.parent_id) && !keep.has(c.id)) { keep.add(c.id); grew = true; } }
      updateComponents((c) => ({ ...c, visible: keep.has(c.id) && (c.kind !== "boundary") }));
    },
    hideSelection: () => updateComponents((c) => (c.selected ? { ...c, visible: false } : c)),
    showAll: () => updateComponents((c) => ({ ...c, visible: c.kind === "boundary" || c.kind === "fluid_domain" || c.kind === "solid_domain" ? c.visible : true })),
    focusSelection: () => get().camera("focus"),
    camera: (type, arg) => set({ cameraCmd: { type, arg, nonce: get().cameraCmd.nonce + 1 } }),

    startRun: async (opts) => {
      const p = get().project;
      if (!p) return;
      try {
        const body: any = { label: opts?.sweep ? "sweep" : "" };
        if (opts?.sweep) body.solver = { run_sweep: true };
        const { run_id, status } = await api.startRun(p.id, body);
        set({ liveRunId: run_id, runStatus: status, playing: false });
        await get().refreshRuns();
        pollRun(run_id);
      } catch (e) {
        set({ error: errMsg(e) });
      }
    },

    runAction: async (a) => {
      const p = get().project;
      const rid = get().liveRunId ?? get().activeRunId;
      if (!p || !rid) return;
      try {
        const { status } = await api.runAction(p.id, rid, a);
        set({ runStatus: status });
        if (a === "restart") pollRun(rid);
        else if (a === "resume" || a === "pause") pollRun(rid);
        else if (a === "cancel") pollRun(rid);
      } catch (e) {
        set({ error: errMsg(e) });
      }
    },

    refreshRuns: async () => {
      const p = get().project;
      if (!p) return;
      const { runs } = await api.runs(p.id);
      set({ runs });
    },

    loadRun: async (rid) => {
      const p = get().project;
      if (!p) return;
      try {
        const [summary, plots] = await Promise.all([api.summary(p.id, rid), api.plots(p.id, rid, get().compareWafers.length ? get().compareWafers : undefined, get().thicknessFace)]);
        const n = summary.meta.n_steps + 1;
        set({ activeRunId: rid, summary, plots, fields: {}, timeIndex: n - 1, stale: false });
        await get().ensureField();
        const z = summary.per_wafer[0]?.z_m;
        if (z !== undefined) await get().doProbe(0, z * 1e3);
      } catch (e) {
        set({ error: errMsg(e) });
      }
    },

    ensureField: async (name) => {
      const { project, activeRunId, colorField, timeIndex, fields } = get();
      const f = name ?? colorField;
      if (!project || !activeRunId) return;
      const key = fieldKey(activeRunId, f, timeIndex);
      if (fields[key]) return;
      try {
        const payload = await api.field(project.id, activeRunId, f, timeIndex >= 0 ? timeIndex : undefined);
        set({ fields: { ...get().fields, [key]: payload } });
      } catch (e) {
        set({ error: errMsg(e) });
      }
    },

    setField: (name) => {
      set({ colorField: name, rangeMode: "auto" });
      get().ensureField(name);
    },

    setTime: (i) => {
      set({ timeIndex: i });
      get().ensureField();
    },

    doProbe: async (r_mm, z_mm) => {
      const { project, activeRunId, timeIndex } = get();
      if (!project || !activeRunId) return;
      set({ probeAt: { r_mm, z_mm } });
      try {
        const res = await api.probe(project.id, activeRunId, r_mm, z_mm, timeIndex >= 0 ? timeIndex : undefined);
        set({ probeResult: res });
      } catch (e) {
        set({ error: errMsg(e) });
      }
    },

    addMeasurePoint: (p) => {
      const pend = get().pendingMeasure;
      if (!pend) set({ pendingMeasure: p });
      else set({ measurements: [...get().measurements, { a: pend, b: p }], pendingMeasure: null });
    },
    clearMeasurements: () => set({ measurements: [], pendingMeasure: null }),
  };
});

// time-playback: advances timeIndex at `speed` x real-time of (n_steps over 8 s)
if (typeof window !== "undefined") {
  useStore.subscribe((s, prev) => {
    if (s.playing && !prev.playing) {
      if (playTimer) clearInterval(playTimer);
      playTimer = setInterval(() => {
        const st = useStore.getState();
        const n = (st.summary?.meta.n_steps ?? 0) + 1;
        if (!st.playing || n <= 1) return;
        const inc = Math.max(1, Math.round((n / 8 / 10) * st.speed));
        const next = st.timeIndex + inc;
        if (next >= n - 1) {
          st.setTime(n - 1);
          useStore.setState({ playing: false });
        } else st.setTime(next);
      }, 100);
    }
    if (!s.playing && prev.playing && playTimer) {
      clearInterval(playTimer);
      playTimer = null;
    }
  });
}

export const selectedIds = (s: State) => s.project?.assembly.components.filter((c) => c.selected).map((c) => c.id) ?? [];
export const currentField = (s: State): FieldPayload | null => {
  if (!s.activeRunId) return null;
  return s.fields[fieldKey(s.activeRunId, s.colorField, s.timeIndex)] ?? null;
};
