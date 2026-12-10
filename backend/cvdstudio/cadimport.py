"""CAD / mesh import: STEP/STP, IGES/IGS (OpenCascade via OCP), STL (trimesh).

Imported geometry is tessellated into triangle meshes stored as project assets and attached to the component
tree under a root 'imported' component (hierarchy preserved when the STEP file carries an XDE assembly
structure; otherwise one component per solid / shell).  Imported CAD is used for visualisation, measurement and
hierarchy; the solver domain always derives from the parametric ReactorSpec (documented limitation).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

STEP_EXT = {".step", ".stp"}
IGES_EXT = {".iges", ".igs"}


@dataclass
class ImportedPart:
    name: str
    vertices: np.ndarray
    faces: np.ndarray
    parent: int | None = None      # index into parts list
    diagnostics: list[str] = field(default_factory=list)


@dataclass
class ImportResult:
    parts: list[ImportedPart]
    diagnostics: list[str]
    source: str
    fmt: str


def _cast(kind: str, shape):
    """TopoDS downcast; the OCP binding exposes either ``Face_s`` or ``Face`` depending on version."""
    from OCP.TopoDS import TopoDS
    fn = getattr(TopoDS, kind + "_s", None) or getattr(TopoDS, kind)
    return fn(shape)


def _slug(s: str) -> str:
    return re.sub(r"[^a-zA-Z0-9_]+", "_", s).strip("_").lower() or "part"


def _tessellate(shape, deflection: float = 0.5, angular: float = 0.3):
    from OCP.BRep import BRep_Tool
    from OCP.BRepMesh import BRepMesh_IncrementalMesh
    from OCP.TopAbs import TopAbs_FACE, TopAbs_REVERSED
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopLoc import TopLoc_Location
    from OCP.TopoDS import TopoDS

    BRepMesh_IncrementalMesh(shape, deflection, False, angular, True)
    verts: list[list[float]] = []
    faces: list[list[int]] = []
    exp = TopExp_Explorer(shape, TopAbs_FACE)
    while exp.More():
        face = _cast('Face', exp.Current())
        loc = TopLoc_Location()
        tri = BRep_Tool.Triangulation_s(face, loc)
        if tri is not None:
            trsf = loc.Transformation()
            base = len(verts)
            for i in range(1, tri.NbNodes() + 1):
                p = tri.Node(i).Transformed(trsf)
                verts.append([p.X(), p.Y(), p.Z()])
            rev = face.Orientation() == TopAbs_REVERSED
            for i in range(1, tri.NbTriangles() + 1):
                a, b, c = tri.Triangle(i).Get()
                faces.append([base + a - 1, base + (c if rev else b) - 1, base + (b if rev else c) - 1])
        exp.Next()
    return np.array(verts, dtype=float).reshape(-1, 3), np.array(faces, dtype=np.int64).reshape(-1, 3)


def _solids(shape) -> list:
    from OCP.TopAbs import TopAbs_SHELL, TopAbs_SOLID
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopoDS import TopoDS
    out = []
    exp = TopExp_Explorer(shape, TopAbs_SOLID)
    while exp.More():
        out.append(_cast('Solid', exp.Current()))
        exp.Next()
    if not out:   # surface models (typical IGES): fall back to shells then the whole shape
        exp = TopExp_Explorer(shape, TopAbs_SHELL)
        while exp.More():
            out.append(_cast('Shell', exp.Current()))
            exp.Next()
    return out or [shape]


def _label_name(label) -> str:
    from OCP.TCollection import TCollection_ExtendedString
    from OCP.TDataStd import TDataStd_Name
    attr = TDataStd_Name()
    if label.FindAttribute(TDataStd_Name.GetID_s(), attr):
        return attr.Get().ToExtString()
    return ""


def _read_step_xde(path: str, scale: float, diag: list[str]) -> list[ImportedPart] | None:
    """Assembly-preserving STEP read through XDE (names + product structure)."""
    try:
        from OCP.IFSelect import IFSelect_RetDone
        from OCP.STEPCAFControl import STEPCAFControl_Reader
        from OCP.TCollection import TCollection_ExtendedString
        from OCP.TDF import TDF_Label
        from OCP.collections import Sequence_TDF_Label as TDF_LabelSequence
        from OCP.TDocStd import TDocStd_Document
        from OCP.XCAFApp import XCAFApp_Application
        from OCP.XCAFDoc import XCAFDoc_DocumentTool
        from OCP.TopLoc import TopLoc_Location

        app = XCAFApp_Application.GetApplication_s()
        doc = TDocStd_Document(TCollection_ExtendedString("XmlOcaf"))
        app.NewDocument(TCollection_ExtendedString("MDTV-XCAF"), doc)
        reader = STEPCAFControl_Reader()
        reader.SetNameMode(True)
        if reader.ReadFile(path) != IFSelect_RetDone or not reader.Transfer(doc):
            return None
        st = XCAFDoc_DocumentTool.ShapeTool_s(doc.Main())
        parts: list[ImportedPart] = []

        def walk(label, parent_idx, depth=0):
            name = _label_name(label) or f"part_{len(parts)+1}"
            comps = TDF_LabelSequence()
            is_asm = st.IsAssembly_s(label)
            if is_asm:
                st.GetComponents_s(label, comps)
                idx = len(parts)
                parts.append(ImportedPart(name, np.zeros((0, 3)), np.zeros((0, 3), dtype=np.int64), parent_idx))
                for i in range(1, comps.Length() + 1):
                    c = comps.Value(i)
                    ref = TDF_Label()
                    if st.GetReferredShape_s(c, ref):
                        # name of the instance if present, else of the referred product
                        inst_name = _label_name(c)
                        walk_ref(ref, idx, inst_name)
                    else:
                        walk(c, idx, depth + 1)
            else:
                shape = st.GetShape_s(label)
                v, f = _tessellate(shape)
                parts.append(ImportedPart(name, v * scale, f, parent_idx))

        def walk_ref(ref, parent_idx, inst_name):
            if inst_name.startswith("=>"):      # OCCT placeholder instance name -> use the referred product name
                inst_name = ""
            name = _label_name(ref) or inst_name or f"part_{len(parts)+1}"
            if st.IsAssembly_s(ref):
                comps = TDF_LabelSequence()
                st.GetComponents_s(ref, comps)
                idx = len(parts)
                parts.append(ImportedPart(name, np.zeros((0, 3)), np.zeros((0, 3), dtype=np.int64), parent_idx))
                for i in range(1, comps.Length() + 1):
                    c = comps.Value(i)
                    r2 = TDF_Label()
                    if st.GetReferredShape_s(c, r2):
                        walk_ref(r2, idx, _label_name(c))
            else:
                shape = st.GetShape_s(ref)
                v, f = _tessellate(shape)
                parts.append(ImportedPart(name, v * scale, f, parent_idx))

        free = TDF_LabelSequence()
        st.GetFreeShapes(free)
        for i in range(1, free.Length() + 1):
            walk(free.Value(i), None)
        return parts or None
    except Exception as e:  # noqa: BLE001
        diag.append(f"XDE assembly read unavailable ({type(e).__name__}: {e}); falling back to solid-level import")
        return None


def import_cad(path: str, unit_scale: float = 1e-3, deflection: float = 0.5) -> ImportResult:
    """Import STEP/IGES/STL. ``unit_scale`` converts file units to metres (STEP/IGES default mm -> m)."""
    p = Path(path)
    ext = p.suffix.lower()
    diag: list[str] = []
    parts: list[ImportedPart] = []
    if ext in STEP_EXT | IGES_EXT:
        if not p.exists() or p.stat().st_size == 0:
            raise ValueError(f"missing or empty CAD file: {path}")
        if ext in STEP_EXT:
            xde = _read_step_xde(str(p), unit_scale, diag)
            if xde:
                parts = xde
        if not parts:
            from OCP.IFSelect import IFSelect_RetDone
            if ext in STEP_EXT:
                from OCP.STEPControl import STEPControl_Reader
                rd = STEPControl_Reader()
            else:
                from OCP.IGESControl import IGESControl_Reader
                rd = IGESControl_Reader()
            if rd.ReadFile(str(p)) != IFSelect_RetDone:
                raise ValueError(f"{p.name}: file could not be read as {ext[1:].upper()} (corrupt or wrong format)")
            if rd.TransferRoots() == 0:
                raise ValueError(f"{p.name}: no transferable geometry")
            shape = rd.OneShape()
            for k, s in enumerate(_solids(shape)):
                v, f = _tessellate(s, deflection)
                parts.append(ImportedPart(f"solid_{k+1}", v * unit_scale, f, None))
        fmt = "STEP" if ext in STEP_EXT else "IGES"
    elif ext == ".stl":
        import trimesh
        if not p.exists() or p.stat().st_size == 0:
            raise ValueError(f"missing or empty STL file: {path}")
        try:
            m = trimesh.load(str(p), force="mesh")
        except Exception as e:  # noqa: BLE001
            raise ValueError(f"{p.name}: cannot parse STL ({e})") from e
        if len(getattr(m, "faces", [])) == 0:
            raise ValueError(f"{p.name}: STL contains no triangles")
        parts.append(ImportedPart(_slug(p.stem), np.asarray(m.vertices) * unit_scale, np.asarray(m.faces, dtype=np.int64), None))
        fmt = "STL"
    else:
        raise ValueError(f"unsupported CAD extension '{ext}'")
    # validation
    import trimesh
    for part in parts:
        if len(part.faces) == 0:
            if part.vertices.size == 0:
                continue   # assembly node
            part.diagnostics.append("ERROR empty tessellation")
            continue
        if not np.isfinite(part.vertices).all():
            part.diagnostics.append("ERROR non-finite vertex coordinates")
        tm = trimesh.Trimesh(part.vertices, part.faces, process=True)
        if not tm.is_watertight:
            part.diagnostics.append("WARNING mesh is not watertight (open or non-manifold surface)")
        elif tm.volume <= 0:
            part.diagnostics.append("WARNING non-positive volume (inverted normals?)")
        ext_m = float(np.max(tm.extents)) if len(tm.vertices) else 0.0
        if ext_m > 10.0:
            part.diagnostics.append(f"WARNING extent {ext_m:.1f} m: check import units (unit_scale={unit_scale})")
        if 0 < ext_m < 1e-4:
            part.diagnostics.append(f"WARNING extent {ext_m*1e6:.1f} um: check import units (unit_scale={unit_scale})")
    for part in parts:
        diag.extend(f"{part.name}: {d}" for d in part.diagnostics)
    if not any(len(p_.faces) for p_ in parts):
        diag.append("ERROR no renderable geometry found in file")
    return ImportResult(parts, diag, p.name, fmt)


def parts_to_components(res: ImportResult, root_id: str, parent_id: str, store_asset) -> list:
    """Create Components (root + parts) and persist each tessellation through ``store_asset(key, v, f)``."""
    from .schemas import Component, GeometryRef, Transform
    comps = [Component(id=root_id, name=f"Imported: {res.source}", kind="imported", parent_id=parent_id,
                       material_id="stainless_316", geometry=None, transform=Transform(),
                       props={"format": res.fmt, "user_added": True, "solver_included": False,
                              "diagnostics": res.diagnostics})]
    ids: list[str] = []
    for i, part in enumerate(res.parts):
        cid = f"{root_id}__{i+1}_{_slug(part.name)}"
        ids.append(cid)
        par = root_id if part.parent is None else ids[part.parent]
        if len(part.faces) == 0:
            comps.append(Component(id=cid, name=part.name, kind="imported", parent_id=par, material_id="stainless_316",
                                   geometry=None, props={"user_added": True, "assembly_node": True}))
            continue
        key = f"assets/{cid}.npz"
        store_asset(key, part.vertices.astype(np.float32), part.faces.astype(np.int32))
        comps.append(Component(id=cid, name=part.name, kind="imported", parent_id=par, material_id="stainless_316",
                               geometry=GeometryRef(type="mesh", asset=key, params={"n_vertices": len(part.vertices),
                                                                                    "n_faces": len(part.faces)}),
                               props={"user_added": True, "solver_included": False, "diagnostics": part.diagnostics}))
    return comps
