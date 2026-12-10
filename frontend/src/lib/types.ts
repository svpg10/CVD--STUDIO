export interface Transform {
  position: [number, number, number];
  rotation_deg: [number, number, number];
}
export interface GeometryRef {
  type: "tube" | "cylinder" | "cone" | "lathe" | "box" | "mesh";
  params: Record<string, any>;
  asset?: string | null;
}
export interface Component {
  id: string;
  name: string;
  kind: string;
  parent_id: string | null;
  material_id: string;
  geometry: GeometryRef | null;
  transform: Transform;
  visible: boolean;
  selected: boolean;
  index: number | null;
  exploded_offset: [number, number, number];
  props: Record<string, any>;
}
export interface Assembly {
  orientation: "vertical" | "horizontal";
  components: Component[];
}
export interface ReactorSpec {
  orientation: "vertical" | "horizontal";
  name: string;
  wafer_diameter_m: number;
  wafer_thickness_m: number;
  n_wafers: number;
  pitch_m: number;
  tube_inner_radius_m: number;
  tube_wall_m: number;
  tube_length_m: number;
  n_heater_zones: number;
  heated_length_m: number;
  heater_thickness_m: number;
  insulation_thickness_m: number;
  housing_wall_m: number;
  inlet_radius_m: number;
  outlet_radius_m: number;
  flange_thickness_m: number;
  flange_overhang_m: number;
  n_boat_rods: number;
  boat_rod_radius_m: number;
}
export interface ProcessParams {
  temperature_K: number;
  pressure_Pa: number;
  precursor: string;
  precursor_flow_sccm: number;
  carrier: string;
  carrier_flow_sccm: number;
  deposition_time_s: number;
  film_id: string;
  kinetics_A_m_s: number | null;
  kinetics_Ea_J_mol: number | null;
  zone_offsets_K: number[];
  initial_temperature_K: number | null;
}
export interface PhysicsConfig {
  wafer_emissivity: number;
  wall_emissivity: number;
  stack_edge_view_factor: number;
  flange_temperature_K: number;
  zone_blend_m: number;
  end_decay_m: number;
  include_wall_deposition: boolean;
  include_gas_expansion: boolean;
}
export interface MeshSettings {
  base_size_m: number;
  edge_size_m: number;
  algorithm: "delaunay" | "frontal";
  generate_3d_inspection: boolean;
}
export interface SolverSettings {
  n_time_steps: number;
  radial_cells: number;
  picard_tol: number;
  picard_max_iter: number;
  coupling_tol: number;
  coupling_max_iter: number;
  checkpoint_every_steps: number;
  n_snapshots: number;
  run_sweep: boolean;
  sweep_T_range_K: [number, number];
  sweep_P_range_Pa: [number, number];
  sweep_n: number;
}
export interface RunRecord {
  id: string;
  created: string;
  status: string;
  label: string;
  summary: Record<string, any>;
  live?: RunStatus;
}
export interface Project {
  id: string;
  name: string;
  format_version: number;
  reactor: ReactorSpec;
  assembly: Assembly;
  process: ProcessParams;
  physics: PhysicsConfig;
  mesh: MeshSettings;
  solver: SolverSettings;
  boundary_conditions: Record<string, any>;
  runs: RunRecord[];
  imports: Record<string, any>[];
  ui: Record<string, any>;
  diagnostics?: string[];
  solver_domain?: Record<string, any>;
}
export interface RunStatus {
  id?: string;
  state: "queued" | "running" | "paused" | "completed" | "failed" | "cancelled";
  fraction: number;
  message?: string;
  has_checkpoint?: boolean;
  has_results?: boolean;
  elapsed_s?: number;
  summary?: Summary;
}
export interface Summary {
  mean_thickness_nm: number;
  uniformity_cv_pct: number;
  deposition_rate_nm_min: number;
  simulation_time_s: number;
  wiwnu_cv_mean_pct: number;
  wiwnu_cv_worst_pct: number;
  wtwnu_cv_pct: number;
  wtwnu_range_pct: number;
  precursor_depletion_pct: number;
  min_thickness_nm: number;
  max_thickness_nm: number;
  uniformity_definition: string;
}
export interface WaferStats {
  mean: number;
  std: number;
  min: number;
  max: number;
  cv_pct: number;
  range_pct: number;
}
export interface PerWafer {
  index: number;
  id: string;
  z_m: number;
  front: WaferStats;
  back: WaferStats;
  T_mean_K: number;
  T_center_K: number;
}
export interface RunSummaryPayload {
  summary: Summary;
  per_wafer: PerWafer[];
  diagnostics: Record<string, any>;
  meta: Record<string, any>;
  fields: { name: string; label: string; unit: string }[];
}
export interface FieldPayload {
  name: string;
  label: string;
  unit: string;
  min: number;
  max: number;
  representation: string;
  solution_class: string;
  time_s: number;
  time_index: number;
  n_times: number;
  [k: string]: any;
}
export interface ProbeResult {
  position_mm: [number, number];
  time_s: number;
  temperature_K: number | null;
  pressure_Pa: number;
  concentration_mol_m3: number;
  film_thickness_nm: number;
  deposition_rate_nm_min: number;
  nearest_wafer: number;
  sources: Record<string, string>;
}
export type FieldName =
  | "temperature"
  | "film_thickness"
  | "pressure"
  | "velocity"
  | "concentration"
  | "deposition_rate"
  | "mesh_quality";
