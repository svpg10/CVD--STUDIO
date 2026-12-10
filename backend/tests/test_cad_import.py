import numpy as np
import pytest
import trimesh

pytest.importorskip("OCP")
from OCP.BRep import BRep_Builder
from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder
from OCP.gp import gp_Ax2, gp_Dir, gp_Pnt, gp_Trsf, gp_Vec
from OCP.IGESControl import IGESControl_Writer
from OCP.STEPCAFControl import STEPCAFControl_Writer
from OCP.STEPControl import STEPControl_AsIs, STEPControl_Writer
from OCP.TCollection import TCollection_ExtendedString
from OCP.TDataStd import TDataStd_Name
from OCP.TDocStd import TDocStd_Document
from OCP.TopLoc import TopLoc_Location
from OCP.TopoDS import TopoDS_Compound
from OCP.XCAFApp import XCAFApp_Application
from OCP.XCAFDoc import XCAFDoc_DocumentTool

from cvdstudio.cadimport import import_cad, parts_to_components


def _shapes():
    box = BRepPrimAPI_MakeBox(10, 20, 30).Shape()      # mm: volume 6000 mm3
    cyl = BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(50, 0, 0), gp_Dir(0, 0, 1)), 5, 40).Shape()
    return box, cyl


@pytest.fixture(scope="module")
def files(tmp_path_factory):
    d = tmp_path_factory.mktemp("cad")
    box, cyl = _shapes()
    comp = TopoDS_Compound(); b = BRep_Builder(); b.MakeCompound(comp); b.Add(comp, box); b.Add(comp, cyl)
    w = STEPControl_Writer(); w.Transfer(comp, STEPControl_AsIs); w.Write(str(d / "two.step"))
    w = IGESControl_Writer(); w.AddShape(comp); w.Write(str(d / "two.igs"))
    app = XCAFApp_Application.GetApplication_s()
    doc = TDocStd_Document(TCollection_ExtendedString("XmlOcaf"))
    app.NewDocument(TCollection_ExtendedString("MDTV-XCAF"), doc)
    st = XCAFDoc_DocumentTool.ShapeTool_s(doc.Main())
    asm, lb, lc = st.NewShape(), st.AddShape(box, False), st.AddShape(cyl, False)
    TDataStd_Name.Set_s(asm, TCollection_ExtendedString("Furnace_Assembly"))
    TDataStd_Name.Set_s(lb, TCollection_ExtendedString("Base_Block"))
    TDataStd_Name.Set_s(lc, TCollection_ExtendedString("Heater_Rod"))
    st.AddComponent(asm, lb, TopLoc_Location()); st.AddComponent(asm, lc, TopLoc_Location())
    st.UpdateAssemblies()
    cw = STEPCAFControl_Writer(); cw.SetNameMode(True); cw.Transfer(doc); cw.Write(str(d / "asm.step"))
    trimesh.creation.box(extents=(0.01, 0.02, 0.03)).export(str(d / "box.stl"))
    (d / "garbage.step").write_text("this is not a step file")
    (d / "empty.stl").write_bytes(b"")
    return d


def test_step_geometry_and_units(files):
    r = import_cad(str(files / "two.step"))
    solids = [p for p in r.parts if len(p.faces)]
    assert len(solids) == 2
    vols = sorted(trimesh.Trimesh(p.vertices, p.faces).volume for p in solids)
    assert vols[1] == pytest.approx(6000e-9, rel=1e-6)                       # 10x20x30 mm in m^3
    assert vols[0] == pytest.approx(np.pi * 25 * 40 * 1e-9, rel=0.02)        # tessellated cylinder
    assert not [d for d in r.diagnostics if d.startswith("ERROR")]


def test_step_assembly_hierarchy_and_names_preserved(files):
    r = import_cad(str(files / "asm.step"))
    names = [p.name for p in r.parts]
    assert names == ["Furnace_Assembly", "Base_Block", "Heater_Rod"]
    assert [p.parent for p in r.parts] == [None, 0, 0]
    store = {}
    comps = parts_to_components(r, "imp", "reactor", lambda k, v, f: store.__setitem__(k, (v, f)))
    by = {c.id: c for c in comps}
    root = by["imp"]
    kids = [c for c in comps if c.parent_id == "imp"]
    assert len(kids) == 1 and kids[0].name == "Furnace_Assembly"
    leaf = [c for c in comps if c.parent_id == kids[0].id]
    assert sorted(c.name for c in leaf) == ["Base_Block", "Heater_Rod"] and all(c.geometry.type == "mesh" for c in leaf)
    assert len(store) == 2


def test_iges_and_stl(files):
    r = import_cad(str(files / "two.igs"))
    assert sum(len(p.faces) for p in r.parts) > 0
    s = import_cad(str(files / "box.stl"), unit_scale=1.0)
    m = trimesh.Trimesh(s.parts[0].vertices, s.parts[0].faces)
    assert m.is_watertight and m.volume == pytest.approx(0.01 * 0.02 * 0.03, rel=1e-9)


def test_invalid_files_are_diagnosed_not_crashed(files):
    with pytest.raises(ValueError):
        import_cad(str(files / "garbage.step"))
    with pytest.raises(ValueError):
        import_cad(str(files / "nonexistent.step"))
    with pytest.raises(Exception):
        import_cad(str(files / "empty.stl"))
    r = import_cad(str(files / "box.stl"), unit_scale=1000.0)     # wrong unit -> flagged
    assert any("check import units" in d for d in r.diagnostics)
