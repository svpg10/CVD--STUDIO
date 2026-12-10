"""Project storage + native versioned ``.cvdproj`` format (zip: manifest.json, project.json, assets/, runs/).

Working copies live in ``<data>/projects/<id>/``. ``export``/``save_as`` package them into a .cvdproj with a SHA-256
manifest; ``open`` validates checksums, migrates older ``format_version`` payloads, validates against the schema and
reports missing assets / invalid geometry as diagnostics instead of failing silently.
"""
from __future__ import annotations

import hashlib
import io
import json
import shutil
import time
import uuid
import zipfile
from pathlib import Path
from typing import Callable

import numpy as np

from .geometry import build_assembly
from .library import reactor_spec
from .schemas import PROJECT_FORMAT_VERSION, Assembly, Project, ReactorSpec, RunRecord

APP_ID = "cvd-studio"


# --------------------------------------------------------------------------- migrations
def _migrate_0_to_1(d: dict) -> dict:
    """v0 = early development snapshots: flat {name, reactor: {...dims}, process: {...}} without an assembly tree."""
    d = dict(d)
    reactor = ReactorSpec(**d.get("reactor", {}))
    d["reactor"] = reactor.model_dump()
    d["assembly"] = build_assembly(reactor).model_dump()
    now = time.strftime("%Y-%m-%dT%H:%M:%S")
    d.setdefault("id", uuid.uuid4().hex[:10])
    d.setdefault("created", now)
    d.setdefault("modified", now)
    d.setdefault("process", {})
    # v0 stored zone offsets under 'zone_delta_K'
    if "zone_delta_K" in d["process"]:
        d["process"]["zone_offsets_K"] = d["process"].pop("zone_delta_K")
    d["format_version"] = 1
    return d


MIGRATIONS: dict[int, Callable[[dict], dict]] = {0: _migrate_0_to_1}


def migrate(d: dict) -> tuple[dict, list[str]]:
    v = int(d.get("format_version", 0))
    notes: list[str] = []
    if v > PROJECT_FORMAT_VERSION:
        raise ValueError(f"project format v{v} is newer than this application (v{PROJECT_FORMAT_VERSION})")
    while v < PROJECT_FORMAT_VERSION:
        if v not in MIGRATIONS:
            raise ValueError(f"no migration path from format v{v}")
        d = MIGRATIONS[v](d)
        notes.append(f"migrated format v{v} -> v{v+1}")
        v = int(d["format_version"])
    return d, notes


# --------------------------------------------------------------------------- store
class ProjectStore:
    def __init__(self, root: Path):
        self.root = Path(root)
        (self.root / "projects").mkdir(parents=True, exist_ok=True)
        (self.root / "files").mkdir(parents=True, exist_ok=True)

    def dir(self, pid: str) -> Path:
        return self.root / "projects" / pid

    def exists(self, pid: str) -> bool:
        return (self.dir(pid) / "project.json").exists()

    def create(self, library_id: str, name: str | None = None) -> Project:
        spec = reactor_spec(library_id)
        pid = uuid.uuid4().hex[:10]
        now = time.strftime("%Y-%m-%dT%H:%M:%S")
        proj = Project(id=pid, name=name or spec.name, created=now, modified=now, reactor=spec,
                       assembly=build_assembly(spec), source_library_id=library_id,
                       boundary_conditions=default_bcs())
        self.save(proj)
        return proj

    def save(self, proj: Project) -> None:
        proj.modified = time.strftime("%Y-%m-%dT%H:%M:%S")
        d = self.dir(proj.id)
        d.mkdir(parents=True, exist_ok=True)
        tmp = d / "project.json.tmp"
        tmp.write_text(proj.model_dump_json(indent=1))
        tmp.replace(d / "project.json")

    def load(self, pid: str) -> Project:
        p = self.dir(pid) / "project.json"
        if not p.exists():
            raise KeyError(pid)
        return Project.model_validate_json(p.read_text())

    def delete(self, pid: str) -> None:
        shutil.rmtree(self.dir(pid), ignore_errors=True)

    def list(self) -> list[dict]:
        out = []
        for p in sorted((self.root / "projects").glob("*/project.json")):
            try:
                d = json.loads(p.read_text())
                out.append({"id": d["id"], "name": d["name"], "modified": d.get("modified"), "orientation": d["reactor"]["orientation"],
                            "n_wafers": d["reactor"]["n_wafers"], "n_runs": len(d.get("runs", [])),
                            "format_version": d.get("format_version")})
            except Exception:  # noqa: BLE001
                out.append({"id": p.parent.name, "name": "(unreadable project)", "error": True})
        return out

    # ---- assets
    def store_asset(self, pid: str, key: str, vertices: np.ndarray, faces: np.ndarray) -> None:
        path = self.dir(pid) / key
        path.parent.mkdir(parents=True, exist_ok=True)
        np.savez_compressed(path, vertices=vertices, faces=faces)

    def load_asset(self, pid: str, key: str) -> dict:
        path = self.dir(pid) / key
        if not path.exists():
            raise FileNotFoundError(key)
        z = np.load(path)
        return {"vertices": z["vertices"].tolist(), "faces": z["faces"].tolist()}

    # ---- .cvdproj
    def export(self, pid: str) -> bytes:
        proj = self.load(pid)
        d = self.dir(pid)
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
            files: dict[str, str] = {}

            def add(arc: str, data: bytes):
                zf.writestr(arc, data)
                files[arc] = hashlib.sha256(data).hexdigest()

            add("project.json", proj.model_dump_json(indent=1).encode())
            for sub in ("assets", "runs"):
                for f in sorted((d / sub).rglob("*")) if (d / sub).exists() else []:
                    if f.is_file() and f.name not in ("worker.log",) and f.suffix != ".tmp":
                        add(str(f.relative_to(d)), f.read_bytes())
            manifest = {"format": "cvdproj", "app": APP_ID, "format_version": proj.format_version, "project_id": proj.id,
                        "name": proj.name, "exported": time.strftime("%Y-%m-%dT%H:%M:%S"), "files": files}
            zf.writestr("manifest.json", json.dumps(manifest, indent=1))
        return buf.getvalue()

    def save_as(self, pid: str, filename: str) -> Path:
        name = Path(filename).name
        if not name.endswith(".cvdproj"):
            name += ".cvdproj"
        out = self.root / "files" / name
        out.write_bytes(self.export(pid))
        return out

    def open_bytes(self, data: bytes, keep_id: bool = False) -> tuple[Project, list[str]]:
        diags: list[str] = []
        try:
            zf = zipfile.ZipFile(io.BytesIO(data))
        except zipfile.BadZipFile as e:
            raise ValueError("not a valid .cvdproj archive (bad zip)") from e
        names = set(zf.namelist())
        if "manifest.json" not in names or "project.json" not in names:
            raise ValueError("not a .cvdproj: manifest.json / project.json missing")
        manifest = json.loads(zf.read("manifest.json"))
        if manifest.get("format") != "cvdproj":
            raise ValueError("manifest format is not 'cvdproj'")
        for arc, digest in manifest.get("files", {}).items():
            if arc not in names:
                diags.append(f"ERROR manifest lists missing file {arc}")
            elif hashlib.sha256(zf.read(arc)).hexdigest() != digest:
                diags.append(f"ERROR checksum mismatch: {arc}")
        raw = json.loads(zf.read("project.json"))
        raw, notes = migrate(raw)
        diags += [f"INFO {n}" for n in notes]
        proj = Project(**raw)
        if not keep_id or self.exists(proj.id):
            proj.id = uuid.uuid4().hex[:10]
        d = self.dir(proj.id)
        d.mkdir(parents=True, exist_ok=True)
        for arc in names:
            if arc.startswith(("assets/", "runs/")) and not arc.endswith("/"):
                tgt = (d / arc).resolve()
                if d.resolve() not in tgt.parents:
                    raise ValueError(f"unsafe path in archive: {arc}")
                tgt.parent.mkdir(parents=True, exist_ok=True)
                tgt.write_bytes(zf.read(arc))
        diags += self.diagnose(proj)
        self.save(proj)
        return proj, diags

    def diagnose(self, proj: Project) -> list[str]:
        out = []
        d = self.dir(proj.id)
        for c in proj.assembly.components:
            if c.geometry and c.geometry.type == "mesh":
                if not c.geometry.asset or not (d / c.geometry.asset).exists():
                    out.append(f"ERROR missing geometry asset for {c.id}: {c.geometry.asset}")
        for p in proj.assembly.validate_hierarchy():
            out.append(f"ERROR hierarchy: {p}")
        for r in proj.runs:
            if r.status == "completed" and not (d / "runs" / r.id / "results.json").exists():
                out.append(f"WARNING run {r.id} marked completed but results are missing")
        out += proj.reactor.diagnostics()
        return out


def default_bcs() -> dict:
    return {
        "inlet": {"component": "bc_inlet", "type": "mass_flow_inlet", "source": "process.precursor_flow_sccm + carrier_flow_sccm"},
        "outlet": {"component": "bc_outlet", "type": "pressure_outlet", "source": "process.pressure_Pa"},
        "heated_wall": {"component": "bc_wall_heated", "type": "wall_temperature_zones", "source": "process.temperature_K + zone_offsets_K"},
        "flanges": {"components": ["bc_flange_in", "bc_flange_out"], "type": "wall_temperature_fixed",
                    "source": "physics.flange_temperature_K"},
        "wafer_surfaces": {"component": "bc_wafer_surfaces", "type": "reactive_surface", "source": "kinetics (A, Ea)"},
    }


def rebuild_assembly(proj: Project, spec: ReactorSpec) -> Assembly:
    """Rebuild the parametric assembly, carrying visibility/selection state and user-added/imported components."""
    new = build_assembly(spec)
    old = proj.assembly.by_id()
    for c in new.components:
        if c.id in old:
            c.visible, c.selected = old[c.id].visible, old[c.id].selected
    ids = {c.id for c in new.components}
    keep = [c for c in proj.assembly.components if c.id not in ids and (c.props.get("user_added") or c.kind == "imported")]
    for c in keep:
        if c.parent_id not in ids and c.parent_id not in {k.id for k in keep}:
            c.parent_id = "reactor"
    new.components.extend(keep)
    return new
