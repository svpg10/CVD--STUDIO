"""Asynchronous simulation jobs: each job is an isolated OS process (``cvdstudio.worker``).

States: queued -> running <-> paused -> completed | failed | cancelled.  Pause/resume use SIGSTOP/SIGCONT on the
worker (real suspension).  Cancel writes a flag file and the worker stops cleanly at the next step boundary,
leaving a checkpoint from which ``restart`` resumes.
"""
from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path

from .solver import SimConfig


class JobManager:
    def __init__(self, root: Path):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self._procs: dict[str, subprocess.Popen] = {}
        self._paused: set[str] = set()
        self._lock = threading.Lock()

    def job_dir(self, job_id: str) -> Path:
        return self.root / job_id

    def submit(self, cfg: SimConfig, label: str = "") -> str:
        job_id = "run_" + time.strftime("%Y%m%d_%H%M%S") + "_" + uuid.uuid4().hex[:6]
        d = self.job_dir(job_id)
        d.mkdir(parents=True)
        (d / "config.json").write_text(json.dumps(cfg.to_json()))
        (d / "meta.json").write_text(json.dumps({"id": job_id, "label": label, "created": time.strftime("%Y-%m-%dT%H:%M:%S"),
                                                "config_hash": cfg.hash()}))
        (d / "status.json").write_text(json.dumps({"state": "queued", "fraction": 0.0, "message": "queued"}))
        self._spawn(job_id, resume=False)
        return job_id

    def _spawn(self, job_id: str, resume: bool) -> None:
        d = self.job_dir(job_id)
        env = dict(os.environ)
        env["PYTHONPATH"] = str(Path(__file__).resolve().parent.parent)
        proc = subprocess.Popen([sys.executable, "-m", "cvdstudio.worker", str(d)] + (["--resume"] if resume else []),
                                cwd=str(Path(__file__).resolve().parent.parent), env=env,
                                stdout=open(d / "worker.log", "ab"), stderr=subprocess.STDOUT, start_new_session=True)
        with self._lock:
            self._procs[job_id] = proc
            self._paused.discard(job_id)

    def status(self, job_id: str) -> dict:
        d = self.job_dir(job_id)
        if not d.exists():
            raise KeyError(job_id)
        st = json.loads((d / "status.json").read_text()) if (d / "status.json").exists() else {"state": "queued"}
        proc = self._procs.get(job_id)
        if proc is not None and st.get("state") == "running" and proc.poll() is not None:
            st = json.loads((d / "status.json").read_text())
            if st.get("state") == "running":   # process died without writing a terminal state
                st = {"state": "failed", "message": f"worker exited with code {proc.returncode}", "fraction": st.get("fraction", 0)}
                (d / "status.json").write_text(json.dumps(st))
        if job_id in self._paused and st.get("state") == "running":
            st = {**st, "state": "paused"}
        meta = json.loads((d / "meta.json").read_text()) if (d / "meta.json").exists() else {}
        return {**meta, **st, "has_checkpoint": (d / "checkpoint.pkl").exists(), "has_results": (d / "results.json").exists()}

    def progress_log(self, job_id: str, tail: int = 50) -> list[dict]:
        p = self.job_dir(job_id) / "progress.jsonl"
        if not p.exists():
            return []
        lines = p.read_text().splitlines()[-tail:]
        return [json.loads(x) for x in lines if x.strip()]

    def cancel(self, job_id: str) -> None:
        d = self.job_dir(job_id)
        (d / "cancel").write_text("1")
        proc = self._procs.get(job_id)
        if proc and proc.poll() is None:
            if job_id in self._paused:
                os.killpg(proc.pid, signal.SIGCONT)
                self._paused.discard(job_id)

    def pause(self, job_id: str) -> None:
        proc = self._procs.get(job_id)
        if not proc or proc.poll() is not None:
            raise RuntimeError("job is not running")
        os.killpg(proc.pid, signal.SIGSTOP)
        self._paused.add(job_id)

    def resume_paused(self, job_id: str) -> None:
        proc = self._procs.get(job_id)
        if proc and job_id in self._paused:
            os.killpg(proc.pid, signal.SIGCONT)
            self._paused.discard(job_id)

    def restart(self, job_id: str) -> None:
        st = self.status(job_id)
        if st["state"] not in ("cancelled", "failed"):
            raise RuntimeError(f"cannot restart a {st['state']} job")
        d = self.job_dir(job_id)
        if (d / "cancel").exists():
            (d / "cancel").unlink()
        resume = (d / "checkpoint.pkl").exists()
        (d / "status.json").write_text(json.dumps({"state": "queued", "fraction": st.get("fraction", 0.0),
                                                   "message": "restarting from checkpoint" if resume else "restarting"}))
        self._spawn(job_id, resume=resume)

    def wait(self, job_id: str, timeout: float = 600.0, poll: float = 0.1) -> dict:
        t0 = time.time()
        while time.time() - t0 < timeout:
            st = self.status(job_id)
            if st["state"] in ("completed", "failed", "cancelled"):
                return st
            time.sleep(poll)
        raise TimeoutError(job_id)

    def list(self) -> list[dict]:
        return [self.status(p.name) for p in sorted(self.root.glob("run_*"))]
