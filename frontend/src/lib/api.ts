import type { FieldPayload, Project, ProbeResult, RunStatus, RunSummaryPayload } from "./types";

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

async function req<T>(method: string, url: string, body?: unknown, form?: FormData): Promise<T> {
  const init: RequestInit = { method };
  if (form) init.body = form;
  else if (body !== undefined) {
    init.headers = { "Content-Type": "application/json" };
    init.body = JSON.stringify(body);
  }
  const res = await fetch(url, init);
  if (!res.ok) {
    let msg = res.statusText;
    try {
      const j = await res.json();
      msg = typeof j.detail === "string" ? j.detail : JSON.stringify(j.detail ?? j);
    } catch {
      /* ignore */
    }
    throw new ApiError(res.status, msg);
  }
  return (await res.json()) as T;
}

export const api = {
  health: () => req<{ status: string }>("GET", "/api/health"),
  library: () => req<{ reactors: any[]; component_templates: any[] }>("GET", "/api/library"),
  materials: () => req<{ gases: any; solids: any; films: any }>("GET", "/api/materials"),
  physicsDocs: () => req<{ equations: { module: string; equation: string }[]; assumptions: string[]; solution_class: string }>("GET", "/api/physics"),
  gasProps: (T: number, P: number, x: number) => req<any>("GET", `/api/gas-properties?T=${T}&P=${P}&x_precursor=${x}`),
  listProjects: () => req<{ projects: any[]; files: string[] }>("GET", "/api/projects"),
  newProject: (library_id: string, name?: string) => req<Project>("POST", "/api/projects", { library_id, name }),
  getProject: (id: string) => req<Project>("GET", `/api/projects/${id}`),
  deleteProject: (id: string) => req<any>("DELETE", `/api/projects/${id}`),
  patchConfig: (id: string, patch: Record<string, any>) => req<Project>("PATCH", `/api/projects/${id}/config`, patch),
  putReactor: (id: string, spec: Record<string, any>) => req<Project>("PUT", `/api/projects/${id}/reactor`, spec),
  setComponentState: (id: string, updates: { id: string; visible?: boolean; selected?: boolean }[], exclusive = false) =>
    req<{ ok: boolean; selected: string[] }>("POST", `/api/projects/${id}/components/state`, { updates, exclusive_selection: exclusive }),
  addComponent: (id: string, template: string, parent_id: string, params: Record<string, any> = {}) =>
    req<any>("POST", `/api/projects/${id}/components`, { template, parent_id, params }),
  deleteComponent: (id: string, cid: string) => req<any>("DELETE", `/api/projects/${id}/components/${cid}`),
  asset: (id: string, key: string) => req<{ vertices: number[][]; faces: number[][] }>("GET", `/api/projects/${id}/assets/${key}`),
  makeMesh: (id: string) => req<any>("POST", `/api/projects/${id}/mesh`),
  getMesh: (id: string) => req<any>("GET", `/api/projects/${id}/mesh`),
  importFile: (id: string, file: File, unitScale = 1e-3) => {
    const f = new FormData();
    f.append("file", file);
    return req<{ import: any; project: Project }>("POST", `/api/projects/${id}/import?unit_scale=${unitScale}`, undefined, f);
  },
  saveAs: (id: string, filename: string) => req<{ path: string; name: string; size: number }>("POST", `/api/projects/${id}/save-as`, { filename }),
  openSaved: (filename: string) => req<{ project: Project; diagnostics: string[] }>("POST", "/api/projects/open-file", { filename }),
  openUpload: (file: File) => {
    const f = new FormData();
    f.append("file", file);
    return req<{ project: Project; diagnostics: string[] }>("POST", "/api/projects/open", undefined, f);
  },
  exportUrl: (id: string) => `/api/projects/${id}/export`,
  startRun: (id: string, body: { label?: string; process?: any; solver?: any } = {}) => req<{ run_id: string; status: RunStatus }>("POST", `/api/projects/${id}/runs`, body),
  runs: (id: string) => req<{ runs: any[] }>("GET", `/api/projects/${id}/runs`),
  runStatus: (id: string, rid: string) => req<{ status: RunStatus; log: any[] }>("GET", `/api/projects/${id}/runs/${rid}`),
  runAction: (id: string, rid: string, action: "cancel" | "pause" | "resume" | "restart") => req<{ status: RunStatus }>("POST", `/api/projects/${id}/runs/${rid}/${action}`),
  deleteRun: (id: string, rid: string) => req<any>("DELETE", `/api/projects/${id}/runs/${rid}`),
  summary: (id: string, rid: string) => req<RunSummaryPayload>("GET", `/api/projects/${id}/runs/${rid}/summary`),
  field: (id: string, rid: string, name: string, t?: number) => req<FieldPayload>("GET", `/api/projects/${id}/runs/${rid}/fields/${name}${t !== undefined ? `?t=${t}` : ""}`),
  plots: (id: string, rid: string, wafers?: number[], face = "front") =>
    req<any>("GET", `/api/projects/${id}/runs/${rid}/plots?face=${face}${wafers?.length ? `&wafers=${wafers.join(",")}` : ""}`),
  probe: (id: string, rid: string, r_mm: number, z_mm: number, t?: number) =>
    req<ProbeResult>("GET", `/api/projects/${id}/runs/${rid}/probe?r_mm=${r_mm}&z_mm=${z_mm}${t !== undefined ? `&t=${t}` : ""}`),
  reportUrl: (id: string, rid: string, fmt: string) => `/api/projects/${id}/runs/${rid}/report?fmt=${fmt}`,
};
