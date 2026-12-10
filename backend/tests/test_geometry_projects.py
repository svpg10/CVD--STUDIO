import io
import json
import zipfile

import pytest

from cvdstudio import library
from cvdstudio.geometry import build_assembly, solver_domain
from cvdstudio.projects import ProjectStore, migrate, rebuild_assembly
from cvdstudio.schemas import ReactorSpec

REQUIRED_KINDS = {"housing", "insulation", "heater", "tube", "flange", "inlet", "distribution", "exhaust", "boat", "support",
                  "wafer", "fluid_domain", "solid_domain", "boundary"}


@pytest.mark.parametrize("lib_id", list(library.REACTORS))
def test_assembly_has_all_required_components(lib_id):
    spec = library.reactor_spec(lib_id)
    asm = build_assembly(spec)
    kinds = {c.kind for c in asm.components}
    assert REQUIRED_KINDS <= kinds, REQUIRED_KINDS - kinds
    assert asm.validate_hierarchy() == []
    ids = [c.id for c in asm.components]
    assert len(ids) == len(set(ids))
    wafers = [c for c in asm.components if c.kind == "wafer"]
    assert len(wafers) == spec.n_wafers
    assert [w.id for w in wafers] == [f"wafer_{i+1}" for i in range(spec.n_wafers)]
    assert len([c for c in asm.components if c.kind == "heater"]) == spec.n_heater_zones
    assert len([c for c in asm.components if c.kind == "support"]) == spec.n_wafers
    for c in asm.components:
        assert c.material_id and isinstance(c.visible, bool) and isinstance(c.selected, bool)
        assert c.geometry is not None or c.kind in ("assembly", "imported")
    # every component reaches the root
    by = asm.by_id()
    for c in asm.components:
        cur = c
        while cur.parent_id:
            cur = by[cur.parent_id]
        assert cur.id == "reactor"


def test_vertical_vs_horizontal_root_transform():
    v = build_assembly(library.reactor_spec("vertical_lpcvd_6")).by_id()["reactor"]
    h = build_assembly(library.reactor_spec("horizontal_lpcvd_6")).by_id()["reactor"]
    assert v.transform.rotation_deg == (0, 0, 0) and h.transform.rotation_deg == (0, 90, 0)


def test_parametric_change_updates_assembly_and_solver_domain_consistently():
    spec = library.reactor_spec("vertical_lpcvd_6")
    a1, d1 = build_assembly(spec), solver_domain(spec)
    spec2 = spec.model_copy(update={"n_wafers": 9, "pitch_m": 0.025})
    a2, d2 = build_assembly(spec2), solver_domain(spec2)
    assert len([c for c in a2.components if c.kind == "wafer"]) == 9 and d2.n_wafers == 9
    by = a2.by_id()
    for i, z in enumerate(d2.wafer_z):
        assert by[f"wafer_{i+1}"].transform.position[2] == pytest.approx(z)
        assert by[f"wafer_{i+1}"].geometry.params["radius"] == pytest.approx(d2.wafer_radius)
    assert d2.pitch == 0.025 and d1.pitch == 0.030


@pytest.mark.parametrize("bad", [
    {"tube_inner_radius_m": 0.155},                      # 5 mm clearance
    {"n_wafers": 40, "pitch_m": 0.030},                  # stack too tall
    {"pitch_m": 0.0009},                                 # pitch < 1.5 t
    {"heated_length_m": 0.9},                            # longer than tube
])
def test_invalid_geometry_rejected(bad):
    with pytest.raises(Exception):
        ReactorSpec(**{**library.reactor_spec("vertical_lpcvd_6").model_dump(), **bad})


def test_save_reload_roundtrip_preserves_everything(tmp_path):
    st = ProjectStore(tmp_path)
    p = st.create("vertical_lpcvd_6", "My project")
    p.process.temperature_K = 900.0
    p.assembly.components[5].visible = False
    p.assembly.by_id()["wafer_2"].selected = True
    st.save(p)
    path = st.save_as(p.id, "roundtrip")
    st2 = ProjectStore(tmp_path / "other")
    q, diags = st2.open_bytes(path.read_bytes())
    assert [d for d in diags if d.startswith("ERROR")] == []
    assert q.assembly.model_dump() == p.assembly.model_dump()
    assert q.process.temperature_K == 900.0 and q.reactor == p.reactor and q.physics == p.physics
    assert q.boundary_conditions == p.boundary_conditions
    assert [c.id for c in q.assembly.components] == [c.id for c in p.assembly.components]


def test_corrupted_and_invalid_archives(tmp_path):
    st = ProjectStore(tmp_path)
    p = st.create("vertical_lpcvd_6")
    data = st.export(p.id)
    with pytest.raises(ValueError):
        st.open_bytes(b"not a zip")
    # tamper with project.json -> checksum error reported
    zin = zipfile.ZipFile(io.BytesIO(data))
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zout:
        for n in zin.namelist():
            blob = zin.read(n)
            if n == "project.json":
                d = json.loads(blob); d["name"] = "tampered"; blob = json.dumps(d).encode()
            zout.writestr(n, blob)
    _, diags = st.open_bytes(buf.getvalue())
    assert any("checksum mismatch" in d for d in diags)
    # missing manifest
    buf2 = io.BytesIO()
    with zipfile.ZipFile(buf2, "w") as z:
        z.writestr("project.json", "{}")
    with pytest.raises(ValueError):
        st.open_bytes(buf2.getvalue())


def test_migration_from_v0_and_future_version_rejected():
    v0 = {"format_version": 0, "name": "old", "reactor": {"n_wafers": 4, "pitch_m": 0.03}, "process": {"temperature_K": 800, "zone_delta_K": [0, 5, 0]}}
    d, notes = migrate(v0)
    assert d["format_version"] == 1 and notes and len(d["assembly"]["components"]) > 20
    assert d["process"]["zone_offsets_K"] == [0, 5, 0]
    with pytest.raises(ValueError):
        migrate({"format_version": 99})


def test_missing_asset_diagnostic_and_rebuild_keeps_user_components(tmp_path):
    from cvdstudio.schemas import Component, GeometryRef
    st = ProjectStore(tmp_path)
    p = st.create("vertical_lpcvd_6")
    p.assembly.components.append(Component(id="imp_1", name="ghost", kind="imported", parent_id="reactor",
                                           geometry=GeometryRef(type="mesh", asset="assets/ghost.npz"), props={"user_added": True}))
    assert any("missing geometry asset for imp_1" in d for d in st.diagnose(p))
    p.assembly.by_id()["wafer_1"].visible = False
    new = rebuild_assembly(p, p.reactor.model_copy(update={"n_wafers": 7}))
    ids = new.by_id()
    assert "imp_1" in ids and "wafer_7" in ids and ids["wafer_1"].visible is False
