"""Parametric LPCVD assembly builder.

``build_assembly(spec)`` returns a real component tree (stable IDs, parent/child hierarchy, materials,
geometry references). The same ``ReactorSpec`` drives the computational domain (``solver_domain``),
so a geometry change updates both the visible assembly and the solver inputs.

Reactor frame: process-tube axis is local +Z; z = 0 is the inlet-side flange face; gas flows toward +Z.
Horizontal reactors use the identical tree under a root transform that rotates the axis to world +X.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

from .schemas import Assembly, Component, GeometryRef, ReactorSpec, Transform


def _c(id_, name, kind, parent, material, geom=None, pos=(0, 0, 0), rot=(0, 0, 0), index=None, visible=True,
       explode=(0, 0, 0), props=None) -> Component:
    return Component(id=id_, name=name, kind=kind, parent_id=parent, material_id=material, geometry=geom,
                     transform=Transform(position=pos, rotation_deg=rot), index=index, visible=visible,
                     exploded_offset=explode, props=props or {})


def _tube(ri, ro, L):
    return GeometryRef(type="tube", params={"r_inner": ri, "r_outer": ro, "length": L})


def _cyl(r, L):
    return GeometryRef(type="cylinder", params={"radius": r, "length": L})


def build_assembly(s: ReactorSpec) -> Assembly:
    L = s.tube_length_m
    Rt = s.tube_inner_radius_m
    Rto = Rt + s.tube_wall_m
    Rw = s.wafer_radius
    zc = 0.5 * L  # centre of the tube in the reactor frame
    comps: list[Component] = []

    root_rot = (0.0, 90.0, 0.0) if s.orientation == "horizontal" else (0.0, 0.0, 0.0)
    comps.append(_c("reactor", s.name, "assembly", None, "stainless_316", None, rot=root_rot,
                    props={"orientation": s.orientation}))

    # --- furnace housing + insulation (radial stack-up around the tube, over the heated length)
    Lh = s.heated_length_m
    R_heat_in = Rto + 0.008
    R_heat_out = R_heat_in + s.heater_thickness_m
    R_ins_out = R_heat_out + s.insulation_thickness_m
    R_hous_out = R_ins_out + s.housing_wall_m
    comps.append(_c("furnace", "Furnace", "assembly", "reactor", "stainless_316", None, pos=(0, 0, zc)))
    comps.append(_c("furnace_housing", "Furnace Housing", "housing", "furnace", "stainless_316",
                    _tube(R_ins_out, R_hous_out, Lh + 2 * s.housing_wall_m), explode=(1, 0, 0)))
    comps.append(_c("furnace_end_cap_in", "Housing End Cap (inlet side)", "housing", "furnace", "stainless_316",
                    _tube(Rto + 0.002, R_hous_out, s.housing_wall_m), pos=(0, 0, -0.5 * Lh - 0.5 * s.housing_wall_m),
                    explode=(0, 0, -1)))
    comps.append(_c("furnace_end_cap_out", "Housing End Cap (outlet side)", "housing", "furnace", "stainless_316",
                    _tube(Rto + 0.002, R_hous_out, s.housing_wall_m), pos=(0, 0, 0.5 * Lh + 0.5 * s.housing_wall_m),
                    explode=(0, 0, 1)))
    comps.append(_c("insulation", "Insulation", "insulation", "furnace", "ceramic_fiber",
                    _tube(R_heat_out, R_ins_out, Lh), explode=(0.6, 0, 0)))
    # heater zones: equal-length axial segments with a small gap
    nz = s.n_heater_zones
    gap = 0.004
    zl = (Lh - gap * (nz - 1)) / nz
    comps.append(_c("heaters", "Heater Elements", "assembly", "furnace", "fecral", None))
    for k in range(nz):
        z_local = -0.5 * Lh + 0.5 * zl + k * (zl + gap)
        comps.append(_c(f"heater_zone_{k+1}", f"Heater Zone {k+1}", "heater", "heaters", "fecral",
                        _tube(R_heat_in, R_heat_out, zl), pos=(0, 0, z_local), index=k + 1, explode=(0.3, 0, 0),
                        props={"z_start": zc + z_local - 0.5 * zl, "z_end": zc + z_local + 0.5 * zl,
                               "zone_index": k + 1, "role": "independent heater zone (setpoint boundary)"}))

    # --- process tube (quartz) with closures
    comps.append(_c("process_chamber", "Process Chamber", "assembly", "reactor", "quartz", None, pos=(0, 0, zc)))
    comps.append(_c("process_tube", "Quartz Process Tube", "tube", "process_chamber", "quartz",
                    _tube(Rt, Rto, L), explode=(0.4, 0, 0)))
    comps.append(_c("fluid_domain", "Fluid Domain (process gas)", "fluid_domain", "process_chamber", "gas",
                    _cyl(Rt, L), visible=False, props={"domain": "fluid"}))
    comps.append(_c("solid_domain_tube", "Solid Domain: tube wall", "solid_domain", "process_chamber", "quartz",
                    _tube(Rt, Rto, L), visible=False, props={"domain": "solid"}))

    # flanges / closures
    fl_r = Rto + s.flange_overhang_m
    comps.append(_c("flange_in", "Inlet Flange / Closure", "flange", "reactor", "stainless_316",
                    _tube(s.inlet_radius_m, fl_r, s.flange_thickness_m), pos=(0, 0, -0.5 * s.flange_thickness_m),
                    explode=(0, 0, -1.2)))
    comps.append(_c("flange_out", "Outlet Flange / Closure", "flange", "reactor", "stainless_316",
                    _tube(s.outlet_radius_m, fl_r, s.flange_thickness_m), pos=(0, 0, L + 0.5 * s.flange_thickness_m),
                    explode=(0, 0, 1.2)))
    comps.append(_c("closure_cone_in", "Inlet Closure Cone", "flange", "reactor", "quartz",
                    GeometryRef(type="cone", params={"r_bottom": s.inlet_radius_m + 0.004, "r_top": Rto, "length": 0.03,
                                                     "r_bottom_inner": s.inlet_radius_m, "r_top_inner": Rt}),
                    pos=(0, 0, -0.015 - s.flange_thickness_m), explode=(0, 0, -0.8)))
    comps.append(_c("closure_cone_out", "Outlet Closure Cone", "flange", "reactor", "quartz",
                    GeometryRef(type="cone", params={"r_bottom": Rto, "r_top": s.outlet_radius_m + 0.004, "length": 0.03,
                                                     "r_bottom_inner": Rt, "r_top_inner": s.outlet_radius_m}),
                    pos=(0, 0, L + 0.015 + s.flange_thickness_m), explode=(0, 0, 0.8)))

    # --- gas inlet, distribution, exhaust
    Lp = 0.12
    comps.append(_c("gas_inlet", "Gas Inlet (precursor + carrier)", "inlet", "reactor", "stainless_316",
                    _tube(s.inlet_radius_m * 0.8, s.inlet_radius_m, Lp),
                    pos=(0, 0, -s.flange_thickness_m - 0.03 - 0.5 * Lp), explode=(0, 0, -1.6)))
    comps.append(_c("gas_distribution", "Gas Distribution", "assembly", "reactor", "stainless_316", None))
    comps.append(_c("distribution_plenum", "Distribution Plenum Plate", "distribution", "gas_distribution", "stainless_316",
                    _cyl(0.8 * Rt, 0.006), pos=(0, 0, 0.03), explode=(0, 0, -0.5),
                    props={"note": "perforated plate; perforation not meshed (reduced-order flow)"}))
    comps.append(_c("gas_injector", "Gas Injector Tube", "distribution", "gas_distribution", "quartz",
                    _tube(0.006, 0.009, s.stack_height + 0.06),
                    pos=(Rw + 0.5 * (Rt - Rw), 0, s.stack_z0 - 0.5 * s.pitch_m + 0.5 * (s.stack_height + 0.06)),
                    explode=(0.8, 0, 0)))
    comps.append(_c("exhaust_port", "Exhaust Port", "exhaust", "reactor", "stainless_316",
                    _tube(s.outlet_radius_m * 0.85, s.outlet_radius_m, Lp),
                    pos=(0, 0, L + s.flange_thickness_m + 0.03 + 0.5 * Lp), explode=(0, 0, 1.6)))
    comps.append(_c("pump_connection", "Pump Connection (to vacuum)", "exhaust", "reactor", "stainless_316",
                    _tube(s.outlet_radius_m * 0.85, s.outlet_radius_m * 1.6, 0.02),
                    pos=(0, 0, L + s.flange_thickness_m + 0.03 + Lp + 0.01), explode=(0, 0, 2.0)))

    # --- boat, supports, wafers
    z0 = s.stack_z0
    zb_lo = z0 - 0.5 * s.pitch_m - 0.006
    zb_hi = z0 + (s.n_wafers - 1) * s.pitch_m + 0.5 * s.pitch_m + 0.006
    comps.append(_c("wafer_boat", "Wafer Boat", "assembly", "process_chamber", "quartz", None, pos=(0, 0, -zc),
                    props={"boat_type": "vertical rod boat" if s.orientation == "vertical" else "horizontal slotted boat"}))
    comps.append(_c("boat_plate_bottom", "Boat Base Plate", "boat", "wafer_boat", "quartz",
                    _cyl(Rw + 0.012, 0.012), pos=(0, 0, zb_lo - 0.006), explode=(0, 0, -0.5)))
    comps.append(_c("boat_plate_top", "Boat Top Plate", "boat", "wafer_boat", "quartz",
                    _cyl(Rw + 0.012, 0.012), pos=(0, 0, zb_hi + 0.006), explode=(0, 0, 0.5)))
    rod_r = Rw + 0.008
    for k in range(s.n_boat_rods):
        ang = math.pi * (0.25 + 2.0 * k / s.n_boat_rods) if s.n_boat_rods == 4 else 2 * math.pi * k / s.n_boat_rods
        # leave the +X side open for wafer loading on rod boats with 4 rods => rods at 45/135/225/315 deg
        comps.append(_c(f"boat_rod_{k+1}", f"Boat Rod {k+1}", "boat", "wafer_boat", "quartz",
                        _cyl(s.boat_rod_radius_m, zb_hi - zb_lo),
                        pos=(rod_r * math.cos(ang), rod_r * math.sin(ang), 0.5 * (zb_lo + zb_hi)),
                        explode=(math.cos(ang), math.sin(ang), 0), index=k + 1))
    comps.append(_c("wafer_stack", "Wafer Stack", "assembly", "wafer_boat", "silicon", None))
    for i in range(s.n_wafers):
        zi = s.wafer_z(i)
        comps.append(_c(f"support_{i+1}", f"Wafer Support {i+1}", "support", "wafer_boat", "quartz",
                        _tube(Rw - 0.012, Rw + 0.004, 0.002), pos=(0, 0, zi - 0.5 * s.wafer_thickness_m - 0.001),
                        index=i + 1, explode=(0, 0, 0.0)))
        comps.append(_c(f"wafer_{i+1}", f"Wafer {i+1}", "wafer", "wafer_stack", "silicon",
                        _cyl(Rw, s.wafer_thickness_m), pos=(0, 0, zi), index=i + 1, explode=(0, 0, 1.0),
                        props={"z_m": zi, "radius_m": Rw, "thickness_m": s.wafer_thickness_m,
                               "front_face": "+axis", "notch": True}))

    # --- named boundary regions (used by solver BC definitions)
    comps.append(_c("boundaries", "Boundary Regions", "assembly", "reactor", "boundary", None))
    comps.append(_c("bc_inlet", "BC: Inlet (mass flow)", "boundary", "boundaries", "boundary", _cyl(s.inlet_radius_m, 0.001),
                    pos=(0, 0, -s.flange_thickness_m - 0.03), visible=False,
                    props={"type": "mass_flow_inlet", "applies_to": ["precursor_flow", "carrier_flow"]}))
    comps.append(_c("bc_outlet", "BC: Outlet (pressure)", "boundary", "boundaries", "boundary", _cyl(s.outlet_radius_m, 0.001),
                    pos=(0, 0, L + s.flange_thickness_m + 0.03), visible=False,
                    props={"type": "pressure_outlet", "applies_to": ["pressure"]}))
    comps.append(_c("bc_wall_heated", "BC: Heated tube wall (zone setpoints)", "boundary", "boundaries", "boundary",
                    _tube(Rt - 0.0005, Rt, Lh), pos=(0, 0, zc), visible=False,
                    props={"type": "wall_temperature_zones", "applies_to": ["temperature", "wall_deposition"]}))
    comps.append(_c("bc_flange_in", "BC: Inlet flange (cold end)", "boundary", "boundaries", "boundary",
                    _cyl(Rt, 0.001), pos=(0, 0, 0), visible=False, props={"type": "wall_temperature_fixed"}))
    comps.append(_c("bc_flange_out", "BC: Outlet flange (cold end)", "boundary", "boundaries", "boundary",
                    _cyl(Rt, 0.001), pos=(0, 0, L), visible=False, props={"type": "wall_temperature_fixed"}))
    comps.append(_c("bc_wafer_surfaces", "BC: Wafer surfaces (reactive)", "boundary", "boundaries", "boundary",
                    _cyl(Rw, s.stack_height), pos=(0, 0, z0 - 0.5 * s.pitch_m + 0.5 * s.stack_height), visible=False,
                    props={"type": "reactive_surface", "applies_to": ["species", "deposition"]}))

    asm = Assembly(orientation=s.orientation, components=comps)
    issues = asm.validate_hierarchy()
    if issues:
        raise ValueError("assembly hierarchy invalid: " + "; ".join(issues))
    return asm


@dataclass
class SolverDomain:
    """Computational geometry derived from the same ReactorSpec as the visible assembly."""
    n_wafers: int
    wafer_radius: float
    wafer_thickness: float
    pitch: float
    wafer_z: list[float]
    stack_z_lo: float
    stack_z_hi: float
    tube_radius: float
    tube_length: float
    heated_z_lo: float
    heated_z_hi: float
    zone_edges: list[float]
    orientation: str

    @property
    def gap_height(self) -> float:
        return self.pitch - self.wafer_thickness

    @property
    def annulus_inner_radius(self) -> float:
        return self.wafer_radius


def solver_domain(s: ReactorSpec) -> SolverDomain:
    zs = [s.wafer_z(i) for i in range(s.n_wafers)]
    zc = 0.5 * s.tube_length_m
    zlo, zhi = zc - 0.5 * s.heated_length_m, zc + 0.5 * s.heated_length_m
    edges = [zlo + k * s.heated_length_m / s.n_heater_zones for k in range(s.n_heater_zones + 1)]
    return SolverDomain(
        n_wafers=s.n_wafers, wafer_radius=s.wafer_radius, wafer_thickness=s.wafer_thickness_m, pitch=s.pitch_m,
        wafer_z=zs, stack_z_lo=zs[0] - 0.5 * s.pitch_m, stack_z_hi=zs[-1] + 0.5 * s.pitch_m,
        tube_radius=s.tube_inner_radius_m, tube_length=s.tube_length_m, heated_z_lo=zlo, heated_z_hi=zhi,
        zone_edges=edges, orientation=s.orientation)
