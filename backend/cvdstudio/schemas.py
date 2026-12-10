"""Pydantic schemas (SI units throughout). Single source of truth for project/solver configuration."""
from __future__ import annotations

from typing import Any, Literal, Optional

from pydantic import BaseModel, Field, field_validator, model_validator

PROJECT_FORMAT_VERSION = 1

ComponentKind = Literal[
    "assembly", "housing", "insulation", "heater", "tube", "chamber", "flange", "inlet", "distribution",
    "exhaust", "boat", "support", "wafer", "fluid_domain", "solid_domain", "boundary", "imported",
]


class Transform(BaseModel):
    position: tuple[float, float, float] = (0.0, 0.0, 0.0)
    rotation_deg: tuple[float, float, float] = (0.0, 0.0, 0.0)  # Euler XYZ, degrees


class GeometryRef(BaseModel):
    """Geometry reference. Primitive axes are local +Z, centred on the local origin.

    tube     : r_inner, r_outer, length
    cylinder : radius, length
    cone     : r_bottom, r_top, length
    lathe    : profile [[r, z], ...] revolved about Z
    box      : size [x, y, z]
    mesh     : asset (key into project assets) holding vertices/faces
    """
    type: Literal["tube", "cylinder", "cone", "lathe", "box", "mesh"]
    params: dict[str, Any] = Field(default_factory=dict)
    asset: Optional[str] = None


class Component(BaseModel):
    id: str
    name: str
    kind: ComponentKind
    parent_id: Optional[str] = None
    material_id: str = "stainless_316"
    geometry: Optional[GeometryRef] = None
    transform: Transform = Field(default_factory=Transform)
    visible: bool = True
    selected: bool = False
    index: Optional[int] = None          # wafer / zone / support index (1-based, from the gas-inlet end)
    exploded_offset: tuple[float, float, float] = (0.0, 0.0, 0.0)  # direction used by exploded view (local frame)
    props: dict[str, Any] = Field(default_factory=dict)


class Assembly(BaseModel):
    orientation: Literal["vertical", "horizontal"]
    components: list[Component]

    def by_id(self) -> dict[str, Component]:
        return {c.id: c for c in self.components}

    def children(self, pid: Optional[str]) -> list[Component]:
        return [c for c in self.components if c.parent_id == pid]

    def validate_hierarchy(self) -> list[str]:
        problems: list[str] = []
        ids = [c.id for c in self.components]
        if len(set(ids)) != len(ids):
            problems.append("duplicate component ids")
        idset = set(ids)
        for c in self.components:
            if c.parent_id is not None and c.parent_id not in idset:
                problems.append(f"{c.id}: missing parent {c.parent_id}")
            if c.geometry is None and c.kind not in ("assembly", "imported"):
                problems.append(f"{c.id}: no geometry reference")
        # cycle detection
        d = self.by_id()
        for c in self.components:
            seen, cur = set(), c
            while cur.parent_id is not None and cur.parent_id in d:
                if cur.id in seen:
                    problems.append(f"{c.id}: parent cycle")
                    break
                seen.add(cur.id)
                cur = d[cur.parent_id]
        return problems


class ReactorSpec(BaseModel):
    """Parametric LPCVD reactor definition. Lengths in metres."""
    orientation: Literal["vertical", "horizontal"] = "vertical"
    name: str = "LPCVD Reactor"
    # wafers / boat
    wafer_diameter_m: float = Field(0.300, gt=0.02, le=0.5)
    wafer_thickness_m: float = Field(775e-6, gt=1e-5, le=5e-3)
    n_wafers: int = Field(6, ge=1, le=150)
    pitch_m: float = Field(0.030, gt=0.0)
    # process tube
    tube_inner_radius_m: float = Field(0.200, gt=0.0)
    tube_wall_m: float = Field(0.004, gt=0.0)
    tube_length_m: float = Field(0.500, gt=0.0)
    # heater / furnace
    n_heater_zones: int = Field(3, ge=1, le=7)
    heated_length_m: float = Field(0.400, gt=0.0)
    heater_thickness_m: float = Field(0.012, gt=0.0)
    insulation_thickness_m: float = Field(0.060, gt=0.0)
    housing_wall_m: float = Field(0.004, gt=0.0)
    # ports
    inlet_radius_m: float = Field(0.015, gt=0.0)
    outlet_radius_m: float = Field(0.025, gt=0.0)
    flange_thickness_m: float = Field(0.020, gt=0.0)
    flange_overhang_m: float = Field(0.030, gt=0.0)
    n_boat_rods: int = Field(4, ge=3, le=6)
    boat_rod_radius_m: float = Field(0.005, gt=0.0)

    @property
    def wafer_radius(self) -> float:
        return 0.5 * self.wafer_diameter_m

    @property
    def stack_height(self) -> float:
        return self.n_wafers * self.pitch_m

    @property
    def stack_z0(self) -> float:
        """z of the first (inlet-side) wafer centre, in the reactor frame (z = 0 at inlet-side flange face)."""
        return 0.5 * (self.tube_length_m - self.stack_height) + 0.5 * self.pitch_m

    def wafer_z(self, i: int) -> float:
        """Axial position of wafer i (0-based) in the reactor frame."""
        return self.stack_z0 + i * self.pitch_m

    @model_validator(mode="after")
    def _check(self):
        problems = self.diagnostics()
        errs = [p for p in problems if p.startswith("ERROR")]
        if errs:
            raise ValueError("; ".join(errs))
        return self

    def diagnostics(self) -> list[str]:
        out: list[str] = []
        if self.pitch_m <= self.wafer_thickness_m * 1.5:
            out.append("ERROR pitch must exceed 1.5x wafer thickness")
        clearance = self.tube_inner_radius_m - self.wafer_radius
        if clearance < 0.01:
            out.append(f"ERROR wafer radius {self.wafer_radius*1e3:.1f} mm leaves {clearance*1e3:.1f} mm to the tube wall (<10 mm; boat rods do not fit)")
        if self.stack_height + self.pitch_m > self.tube_length_m:
            out.append(f"ERROR wafer stack ({self.stack_height*1e3:.0f} mm) does not fit tube length ({self.tube_length_m*1e3:.0f} mm)")
        if self.heated_length_m > self.tube_length_m:
            out.append("ERROR heated length exceeds tube length")
        if self.heated_length_m < self.stack_height:
            out.append("WARNING heated length shorter than wafer stack: end wafers sit outside the heated zone")
        if self.boat_rod_radius_m * 2 > clearance:
            out.append("ERROR boat rods thicker than wafer-to-wall clearance")
        if self.inlet_radius_m > self.tube_inner_radius_m or self.outlet_radius_m > self.tube_inner_radius_m:
            out.append("ERROR port radius exceeds tube radius")
        if clearance > 0.5 * self.wafer_radius:
            out.append("WARNING large annulus: reduced-order well-mixed annulus assumption weakens")
        return out


class ProcessParams(BaseModel):
    temperature_K: float = Field(850.0, ge=400.0, le=1500.0)
    pressure_Pa: float = Field(1000.0, ge=10.0, le=20000.0)
    precursor: str = "SiH4"
    precursor_flow_sccm: float = Field(100.0, ge=0.1, le=5000.0)
    carrier: str = "N2"
    carrier_flow_sccm: float = Field(300.0, ge=0.0, le=20000.0)
    deposition_time_s: float = Field(600.0, ge=1.0, le=86400.0)
    film_id: str = "poly_si"
    # kinetics override (None -> database default). k_s = A exp(-Ea/RT) [m/s], first order.
    kinetics_A_m_s: Optional[float] = Field(None, gt=0)
    kinetics_Ea_J_mol: Optional[float] = Field(None, ge=0)
    zone_offsets_K: list[float] = Field(default_factory=list)  # per heater zone, added to temperature_K
    initial_temperature_K: Optional[float] = Field(None, ge=250.0, le=1500.0)  # None -> start at setpoint

    @field_validator("precursor")
    @classmethod
    def _p(cls, v):
        if v != "SiH4":
            raise ValueError("V1 supports SiH4 precursor only")
        return v

    @field_validator("carrier")
    @classmethod
    def _c(cls, v):
        if v not in ("N2",):
            raise ValueError("V1 supports N2 carrier only")
        return v


class PhysicsConfig(BaseModel):
    wafer_emissivity: float = Field(0.6, gt=0.0, le=1.0)
    wall_emissivity: float = Field(0.9, gt=0.0, le=1.0)
    stack_edge_view_factor: float = Field(1.0, gt=0.0, le=1.0)   # modelling assumption, see docs/PHYSICS.md
    flange_temperature_K: float = Field(450.0, ge=250.0, le=1200.0)  # assumption: cooled end flanges
    zone_blend_m: float = Field(0.05, gt=0.0)
    end_decay_m: float = Field(0.08, gt=0.0)
    include_wall_deposition: bool = True
    include_gas_expansion: bool = True   # SiH4 -> Si + 2 H2 net mole production


class MeshSettings(BaseModel):
    base_size_m: float = Field(0.012, gt=1e-4, le=0.1)
    edge_size_m: float = Field(0.004, gt=1e-4, le=0.1)
    algorithm: Literal["delaunay", "frontal"] = "frontal"
    generate_3d_inspection: bool = False


class SolverSettings(BaseModel):
    n_time_steps: int = Field(60, ge=2, le=2000)
    radial_cells: int = Field(200, ge=20, le=4000)
    picard_tol: float = Field(1e-8, gt=0)
    picard_max_iter: int = Field(25, ge=1, le=200)
    coupling_tol: float = Field(1e-8, gt=0)
    coupling_max_iter: int = Field(30, ge=1, le=200)
    checkpoint_every_steps: int = Field(10, ge=1)
    n_snapshots: int = Field(12, ge=2, le=40)
    run_sweep: bool = False
    sweep_T_range_K: tuple[float, float] = (700.0, 1100.0)
    sweep_P_range_Pa: tuple[float, float] = (500.0, 4000.0)
    sweep_n: int = Field(9, ge=3, le=25)


class RunRecord(BaseModel):
    id: str
    created: str
    status: Literal["queued", "running", "paused", "completed", "failed", "cancelled"]
    label: str = ""
    summary: dict[str, Any] = Field(default_factory=dict)
    config_hash: str = ""


class Project(BaseModel):
    format_version: int = PROJECT_FORMAT_VERSION
    id: str
    name: str
    created: str
    modified: str
    reactor: ReactorSpec
    assembly: Assembly
    process: ProcessParams = Field(default_factory=ProcessParams)
    physics: PhysicsConfig = Field(default_factory=PhysicsConfig)
    mesh: MeshSettings = Field(default_factory=MeshSettings)
    solver: SolverSettings = Field(default_factory=SolverSettings)
    boundary_conditions: dict[str, Any] = Field(default_factory=dict)
    runs: list[RunRecord] = Field(default_factory=list)
    imports: list[dict[str, Any]] = Field(default_factory=list)   # imported CAD/mesh/result records
    source_library_id: Optional[str] = None
    ui: dict[str, Any] = Field(default_factory=dict)              # selection / visibility / camera snapshots
