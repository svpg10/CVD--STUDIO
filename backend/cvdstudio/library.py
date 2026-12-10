"""Built-in reactor library + reusable component templates."""
from __future__ import annotations

from .schemas import Component, GeometryRef, ReactorSpec, Transform

REACTORS: dict[str, dict] = {
    "vertical_lpcvd_6": {
        "title": "Vertical LPCVD - 6 wafer demo (300 mm)",
        "description": "Small vertical hot-wall batch reactor, 6 x 300 mm wafers, 3 heater zones.",
        "spec": ReactorSpec(orientation="vertical", name="LPCVD Reactor", n_wafers=6, pitch_m=0.030, tube_length_m=0.5,
                            heated_length_m=0.4).model_dump(),
    },
    "vertical_lpcvd_25": {
        "title": "Vertical LPCVD - 25 wafer batch (300 mm)",
        "description": "Production-style vertical batch, 25 x 300 mm wafers, 12 mm pitch, 5 heater zones.",
        "spec": ReactorSpec(orientation="vertical", name="Vertical LPCVD Batch", n_wafers=25, pitch_m=0.012,
                            tube_inner_radius_m=0.2, tube_length_m=0.62, heated_length_m=0.5, n_heater_zones=5).model_dump(),
    },
    "horizontal_lpcvd_6": {
        "title": "Horizontal LPCVD - 6 wafer demo (150 mm)",
        "description": "Horizontal hot-wall tube, 6 x 150 mm wafers, 3 zones, gas enters through the door-side end.",
        "spec": ReactorSpec(orientation="horizontal", name="Horizontal LPCVD", wafer_diameter_m=0.150, n_wafers=6,
                            pitch_m=0.012, tube_inner_radius_m=0.10, tube_length_m=1.0, heated_length_m=0.8,
                            inlet_radius_m=0.012, outlet_radius_m=0.02, boat_rod_radius_m=0.004).model_dump(),
    },
    "horizontal_lpcvd_25": {
        "title": "Horizontal LPCVD - 25 wafer batch (150 mm)",
        "description": "Horizontal batch tube, 25 x 150 mm wafers, 8 mm pitch, 3 zones.",
        "spec": ReactorSpec(orientation="horizontal", name="Horizontal LPCVD Batch", wafer_diameter_m=0.150, n_wafers=25,
                            pitch_m=0.008, tube_inner_radius_m=0.10, tube_length_m=1.4, heated_length_m=1.1,
                            inlet_radius_m=0.012, outlet_radius_m=0.02, boat_rod_radius_m=0.004).model_dump(),
    },
}


def list_reactors() -> list[dict]:
    return [{"id": k, "title": v["title"], "description": v["description"], "orientation": v["spec"]["orientation"],
             "n_wafers": v["spec"]["n_wafers"]} for k, v in REACTORS.items()]


def reactor_spec(library_id: str) -> ReactorSpec:
    if library_id not in REACTORS:
        raise KeyError(library_id)
    return ReactorSpec(**REACTORS[library_id]["spec"])


# ---------------------------------------------------------------- component templates
COMPONENT_TEMPLATES: dict[str, dict] = {
    "baffle_disc": {"title": "Baffle disc", "kind": "distribution", "material": "quartz",
                    "defaults": {"radius_m": 0.15, "thickness_m": 0.006, "z_m": 0.1}},
    "dummy_wafer": {"title": "Dummy wafer", "kind": "support", "material": "silicon",
                    "defaults": {"radius_m": 0.15, "thickness_m": 775e-6, "z_m": 0.05}},
    "thermocouple_probe": {"title": "Thermocouple probe", "kind": "support", "material": "quartz",
                           "defaults": {"radius_m": 0.004, "length_m": 0.4, "x_m": 0.17, "z_m": 0.25}},
    "liner_tube": {"title": "Quartz liner", "kind": "tube", "material": "quartz",
                   "defaults": {"r_inner_m": 0.17, "r_outer_m": 0.175, "length_m": 0.4, "z_m": 0.25}},
}


def instantiate_component(template: str, params: dict, comp_id: str, parent_id: str) -> Component:
    if template not in COMPONENT_TEMPLATES:
        raise KeyError(template)
    t = COMPONENT_TEMPLATES[template]
    p = {**t["defaults"], **params}
    if template in ("baffle_disc", "dummy_wafer"):
        geom = GeometryRef(type="cylinder", params={"radius": p["radius_m"], "length": p["thickness_m"]})
        pos = (0.0, 0.0, p["z_m"])
    elif template == "thermocouple_probe":
        geom = GeometryRef(type="cylinder", params={"radius": p["radius_m"], "length": p["length_m"]})
        pos = (p["x_m"], 0.0, p["z_m"])
    else:
        geom = GeometryRef(type="tube", params={"r_inner": p["r_inner_m"], "r_outer": p["r_outer_m"], "length": p["length_m"]})
        pos = (0.0, 0.0, p["z_m"])
    return Component(id=comp_id, name=f"{t['title']} ({comp_id})", kind=t["kind"], parent_id=parent_id,
                     material_id=t["material"], geometry=geom, transform=Transform(position=pos),
                     props={"user_added": True, "template": template, "params": p, "solver_included": False,
                            "note": "geometry-only component: not represented in the reduced-order solver"})
