"""Isolated solver process.  ``python -m cvdstudio.worker <job_dir> [--resume]``

Files in job_dir:  config.json (input) | status.json | progress.jsonl | cancel (flag file) |
                   checkpoint.pkl | results.json + arrays.npz (output)
The API process never imports solver code paths into its own interpreter loop; it only spawns this module.
"""
from __future__ import annotations

import json
import os
import pickle
import signal
import sys
import time
import traceback
from pathlib import Path

import numpy as np


def _replace(tmp: Path, path: Path) -> None:
    # Windows refuses the rename while the API process has `path` open for reading; that lasts milliseconds.
    for _ in range(50):
        try:
            return os.replace(tmp, path)
        except PermissionError:
            time.sleep(0.02)
    os.replace(tmp, path)


def _write_json(path: Path, obj) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(obj, default=_default))
    _replace(tmp, path)


def _default(o):
    if isinstance(o, (np.floating,)):
        return float(o)
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, np.ndarray):
        return o.tolist()
    raise TypeError(type(o))


def main(argv: list[str]) -> int:
    from .solver import Cancelled, Hooks, SimConfig, run_simulation

    job_dir = Path(argv[0])
    resume = "--resume" in argv
    cfg = SimConfig.from_json(json.loads((job_dir / "config.json").read_text()))
    status_path, prog_path = job_dir / "status.json", job_dir / "progress.jsonl"
    cancel_flag = {"v": False}
    signal.signal(signal.SIGTERM, lambda *_: cancel_flag.__setitem__("v", True))
    t0 = time.time()
    last = {"frac": 0.0}

    def progress(frac, msg, **kw):
        last["frac"] = frac
        ev = {"t": time.time(), "fraction": frac, "message": msg, **kw}
        with prog_path.open("a") as f:
            f.write(json.dumps(ev, default=_default) + "\n")
        _write_json(status_path, {"state": "running", "fraction": frac, "message": msg, "pid": os.getpid(),
                                  "elapsed_s": time.time() - t0, "resumed": resume})

    def cancelled():
        return cancel_flag["v"] or (job_dir / "cancel").exists()

    def save_ck(d):
        tmp = job_dir / "checkpoint.pkl.tmp"
        with tmp.open("wb") as f:
            pickle.dump(d, f)
        _replace(tmp, job_dir / "checkpoint.pkl")

    def load_ck():
        p = job_dir / "checkpoint.pkl"
        if resume and p.exists():
            with p.open("rb") as f:
                return pickle.load(f)
        return None

    try:
        if not resume and prog_path.exists():
            prog_path.unlink()
        if (job_dir / "cancel").exists():
            (job_dir / "cancel").unlink()
        progress(0.0, "starting")
        out = run_simulation(cfg, Hooks(progress, cancelled, save_ck, load_ck), msh_path=str(job_dir / "mesh.msh"))
        np.savez_compressed(job_dir / "arrays.npz", **out["arrays"])
        _write_json(job_dir / "results.json", out["results"])
        _write_json(status_path, {"state": "completed", "fraction": 1.0, "message": "completed",
                                  "elapsed_s": time.time() - t0, "summary": out["results"]["summary"]})
        return 0
    except Cancelled as e:
        _write_json(status_path, {"state": "cancelled", "fraction": last["frac"], "message": str(e),
                                  "elapsed_s": time.time() - t0, "restartable": (job_dir / "checkpoint.pkl").exists()})
        return 0
    except Exception as e:  # noqa: BLE001
        _write_json(status_path, {"state": "failed", "fraction": last["frac"], "message": f"{type(e).__name__}: {e}",
                                  "traceback": traceback.format_exc(), "elapsed_s": time.time() - t0})
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
