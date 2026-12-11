# CVD Studio

**A reactor modelling and thin-film uniformity studio for LPCVD batch furnaces, vertical and horizontal.**

Set up a reactor, run a deposition and see how thick the film comes out on every wafer in the batch: in 3-D, as profiles and as a report. The physics runs in a Python backend and the results open in the browser.

> **Not 3-D CFD.** The solver is a reduced-order, axisymmetric model: 2-D r–z thermal FEM, 1-D compressible annular flow, diffusion and reaction in each wafer gap, and plug-flow species transport in the annulus. The app says so wherever results appear (viewport label, legends, report). The equations, assumptions and where each constant comes from are in [PHYSICS.md](PHYSICS.md).

![CVD Studio design concept: reactor view, process controls and result charts](docs/cvd-studio.png)

_Design concept of the interface. The running app draws its views from real solver results, so details differ._

## Contents

- [Why it exists](#why-it-exists)
- [What you can do](#what-you-can-do)
- [Quick start](#quick-start)
- [Deploy](#deploy)
- [How the results stay honest](#how-the-results-stay-honest)
- [Project structure](#project-structure)
- [Status and limits](#status-and-limits)
- [License](#license)

## Why it exists

In an LPCVD furnace the precursor gets used up as it flows past the wafers, so the wafers at the far end of the boat grow thinner films. Full CFD to predict that is slow and hard to set up. CVD Studio solves a reduced model in seconds to minutes, so you can change temperature, pressure or flow and see the wafer-to-wafer and within-wafer uniformity straight away.

## What you can do

| Tab | What it answers |
|---|---|
| Simulation | What does the reactor look like and how thick is each wafer? Model tree (select single wafers, Ctrl or Shift for several, hide, isolate, focus), 3-D and 2-D views with section cuts, explode, probe, measure and snapshot, process sliders, Run, Pause, Stop and Restart, result tiles and seven analysis panels. |
| Geometry | What are the reactor's dimensions? Every parametric dimension (it rebuilds the ~80-part hierarchy), Gmsh meshing with quality stats, and import of STEP, IGES, STL, Gmsh `.msh`, VTK/VTU, JSON and YAML. |
| Physics | Which models and tolerances are on? Thermal and model switches, solver tolerances, a live gas-property table and the equations actually implemented. |
| Results | What did each run give? Run history, a per-wafer table and diagnostics such as mass balance and Thiele moduli. |
| Graphs | Full-size plots with CSV export. |
| Report | An HTML, PDF, Markdown or JSON report built from the stored run. |

Projects are versioned `.cvdproj` files (a zip with a SHA-256 manifest, assets and runs). Older versions are migrated when opened. Three example projects with finished runs are in [`examples/`](examples): open one with the gear button, then **Open .cvdproj file**.

## Quick start

You need Python 3.11 or later (developed on 3.13) and [Node.js](https://nodejs.org) 20 or later (developed on 22).

```bash
git clone https://github.com/svpg10/CVD--STUDIO.git
cd CVD--STUDIO

# backend
cd backend
python -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -r requirements.txt
CVD_DATA_DIR=./data uvicorn cvdstudio.api:app --port 8000

# frontend, in a second terminal
cd frontend
npm install
npm run dev        # open http://localhost:3000
```

In development the frontend forwards `/api` to the backend on port 8000 (see `frontend/next.config.mjs`).

Other commands:

| Command | What it does |
|---|---|
| `cd backend && python -m pytest tests` | Runs the 61 backend tests |
| `cd frontend && npm test` | Runs the frontend unit tests (Vitest) |
| `cd frontend && npm run e2e` | Builds the UI and runs the Playwright tests against the backend on :8000 |
| `cd frontend && npm run build` | Builds the UI and copies it into `backend/cvdstudio/static/` |

For Playwright, `CVD_CHROMIUM=/path/to/chrome` picks a specific browser. Add `?lowpower` to the app's address on machines with weak graphics.

## Deploy

After `npm run build`, the backend serves the interface and the API on one port, so `backend/` is the whole app:

```bash
cd frontend && npm install && npm run build
cd ../backend && CVD_DATA_DIR=./data uvicorn cvdstudio.api:app --host 0.0.0.0 --port 8000
```

Or with Docker, from the repository root:

```bash
docker build -t cvd-studio .
docker run -p 8000:8000 -v cvd-data:/data cvd-studio
```

Projects and runs are stored in `CVD_DATA_DIR` (`/data` in the image), so keep it on a volume.

## How the results stay honest

- The backend tests check the numbers, not only that the code runs: second-order FEM convergence, dilute-limit analytic solutions, the Bessel solution of the gap diffusion–reaction problem (to 2e-4), global species mass balance (about 1e-7), and mesh and time-step sensitivity.
- A parameter sweep gives the same answers as running each point on its own, and restarting from a checkpoint reproduces an uninterrupted run to 1e-9.
- Uniformity comes from the physics of precursor depletion from wafer to wafer. Nothing is tuned to match a reference picture.
- Heater zones are setpoint boundary conditions, and the temperature legend and slice say so.
- Each run is solved in its own process with progress, checkpoints, cancel, pause and restart.

## Project structure

```
backend/cvdstudio/   physics and API: geometry, meshing, thermal, flow, species, kinetics,
                     uniformity, solver, worker, jobs, results, projects, reports, api
backend/tests/       pytest suite: numerics, physics modules, geometry, CAD import, jobs and API
frontend/src/app/    the single page (Next.js App Router, exported as static files)
frontend/src/components/   layout, left panel, 3-D viewport, right panel, charts, pages
frontend/src/lib/    API client, state store, colour maps, field sampling, scene maths
examples/            three .cvdproj files with finished runs, and make_examples.py
Dockerfile           one image: builds the UI, then serves UI and API on port 8000
```

Built with FastAPI, NumPy, SciPy, Gmsh, meshio, trimesh and cadquery-ocp in the backend, and Next.js, React Three Fiber, Plotly and Zustand in the frontend.

## Status and limits

| In this version | Not yet |
|---|---|
| Vertical and horizontal LPCVD, parametric geometry, selectable wafers | Full 3-D CFD or an OpenFOAM adapter (the solver interface is isolated in `worker.py`) |
| 2-D axisymmetric Gmsh mesh with quality metrics; 3-D mesh for inspection only | PECVD, plasma, ALD and APCVD chemistry |
| Transient thermal FEM, compressible annular flow, gap diffusion–reaction, wall deposition, gas expansion | Multi-species and multi-step mechanisms, H2 inhibition, Langmuir–Hinshelwood saturation |
| Isolated background runs with checkpoints | Heater power and controller dynamics, non-axisymmetric effects, injector jets |
| Parameter sweeps, probes, reports | Fitting the model to measured thickness data |
| CAD and mesh import, shown in 3-D | Solving on imported CAD geometry |

- The `poly_si` kinetics use a literature-typical activation energy (about 154 kJ/mol), but the pre-exponential factor A is a calibration default. The `sio2_custom` film is a placeholder. Replace both with your own measured constants under Process → Film chemistry, heater zones & kinetics, or check their sources in the Materials tab.
- On Windows, pausing and resuming a run does not work yet, because it relies on POSIX signals. Linux, macOS and the Docker image are fine.

## License

The code is under the [MIT License](LICENSE).

Made by Venkat Pranav, Santhosh and Sachin.
