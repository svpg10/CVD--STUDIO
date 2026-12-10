import { test, expect, Page } from "@playwright/test";

const API = "http://127.0.0.1:8000";

let PID = "";
test.beforeEach(async ({ request }) => {
  const r = await request.post(`${API}/api/projects`, { data: { library_id: "vertical_lpcvd_6", name: "e2e" } });
  expect(r.ok()).toBeTruthy();
  PID = (await r.json()).id; // each test opens exactly its own fresh project
});

async function open(page: Page) {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  await page.goto(`/?lowpower&project=${PID}`);
  await expect(page.getByTestId("viewport").locator("canvas")).toBeVisible({ timeout: 60_000 });
  await expect(page.getByTestId("node-wafer_1")).toBeVisible();
  return errors;
}

/** number of canvas pixels (sampled) that are strongly saturated and not grey, i.e. field colours */
async function colourfulPixels(page: Page) {
  return page.evaluate(() => {
    const gl = (window as any).__cvdGL;
    const src: HTMLCanvasElement = gl.domElement;
    const c = document.createElement("canvas");
    c.width = src.width; c.height = src.height;
    const ctx = c.getContext("2d")!;
    ctx.drawImage(src, 0, 0);
    const d = ctx.getImageData(0, 0, c.width, c.height).data;
    let n = 0, nonBg = 0;
    for (let i = 0; i < d.length; i += 16) {
      const mx = Math.max(d[i], d[i + 1], d[i + 2]), mn = Math.min(d[i], d[i + 1], d[i + 2]);
      if (mx - mn > 120 && mx > 150) n++;
      if (mx > 40) nonBg++;
    }
    return { n, nonBg };
  });
}

async function runAndWait(page: Page) {
  await page.getByTestId("run").click();
  await expect(page.getByTestId("run-state")).toContainText("completed", { timeout: 120_000 });
  await expect(page.getByTestId("tile-mean-thickness")).toContainText(/\d/);
}

test("loads with model tree, 6 wafers, viewport and solution-class label", async ({ page }) => {
  const errors = await open(page);
  for (let i = 1; i <= 6; i++) await expect(page.getByTestId(`node-wafer_${i}`)).toBeVisible();
  await expect(page.getByTestId("solution-class")).toContainText("axisymmetric");
  for (const t of ["simulation", "geometry", "physics", "results", "graphs", "report"]) await expect(page.getByTestId(`tab-${t}`)).toBeVisible();
  const px = await colourfulPixels(page);
  expect(px.nonBg).toBeGreaterThan(500); // the reactor is actually drawn
  expect(errors).toEqual([]);
});

test("individual wafer selection, multi-select, hide, isolate, persistence", async ({ page, request }) => {
  await open(page);
  await page.getByTestId("node-wafer_3").click();
  await expect(page.getByTestId("selection-info")).toContainText("Wafer 3");
  await page.getByTestId("node-wafer_5").click({ modifiers: ["Control"] });
  await expect(page.getByTestId("selection-info")).toContainText("2 selected");
  await page.getByTestId("hide-sel").click();
  await expect(page.getByTestId("node-wafer_3")).toHaveClass(/hidden/);
  await expect(page.getByTestId("node-wafer_5")).toHaveClass(/hidden/);
  await page.getByTestId("show-all").click();
  await expect(page.getByTestId("node-wafer_3")).not.toHaveClass(/hidden/);
  await page.getByTestId("node-wafer_2").click();
  await page.getByTestId("isolate-sel").click();
  await expect(page.getByTestId("node-wafer_1")).toHaveClass(/hidden/);
  await expect(page.getByTestId("node-wafer_2")).not.toHaveClass(/hidden/);
  // state is persisted in the backend project
  await page.waitForTimeout(800);
  const proj = await (await request.get(`${API}/api/projects/${PID}`)).json();
  const w = (id: string) => proj.assembly.components.find((c: any) => c.id === id);
  expect(w("wafer_2").selected).toBe(true);
  expect(w("wafer_1").visible).toBe(false);
  await page.reload();
  await expect(page.getByTestId("node-wafer_1")).toHaveClass(/hidden/);
  await expect(page.getByTestId("node-wafer_2")).toHaveClass(/sel/);
});

test("clicking a wafer in the 3D viewport selects it", async ({ page }) => {
  await open(page);
  await page.getByTestId("show-streamlines").uncheck();
  // sweep over the canvas centre column; some click must hit a wafer or other component
  const box = (await page.getByTestId("viewport").boundingBox())!;
  let selected = false;
  for (const fy of [0.45, 0.5, 0.55, 0.6, 0.4, 0.65]) {
    await page.mouse.click(box.x + box.width * 0.5, box.y + box.height * fy);
    await page.waitForTimeout(250);
    if (await page.getByTestId("selection-info").count()) { selected = true; break; }
  }
  expect(selected).toBe(true);
});

test("2D / 3D switching keeps the solution-class label", async ({ page }) => {
  await open(page);
  await page.getByTestId("mode-2d").click();
  await expect(page.getByTestId("solution-class")).toContainText("2D axisymmetric");
  await page.getByTestId("mode-3d").click();
  await expect(page.getByTestId("solution-class")).toContainText("3D view");
});

test("run simulation end-to-end: summary, plots, fields, legend, probe, time slider", async ({ page }) => {
  const errors = await open(page);
  await runAndWait(page);
  const mean = parseFloat((await page.getByTestId("tile-mean-thickness").innerText()).match(/[\d.]+/)![0]);
  expect(mean).toBeGreaterThan(10);
  await expect(page.getByTestId("legend")).toContainText("Film Thickness");
  await expect(page.locator('[data-testid="plot-thickness"][data-rendered="1"]')).toBeVisible({ timeout: 30_000 });
  await expect(page.locator('[data-testid="plot-radial"][data-rendered="1"]')).toBeVisible();
  await expect(page.locator('[data-testid="plot-growth"][data-rendered="1"]')).toBeVisible();
  await expect(page.locator('[data-testid="plot-convergence"][data-rendered="1"]')).toBeVisible();
  await expect(page.locator('[data-testid="plot-temp"][data-rendered="1"]')).toBeVisible({ timeout: 30_000 });
  await expect(page.getByTestId("probe-table")).toContainText("Film Thickness");
  const px = await colourfulPixels(page);
  expect(px.n).toBeGreaterThan(300); // field colours are visible in the viewport
  for (const f of ["temperature", "pressure", "velocity", "concentration", "deposition_rate", "mesh_quality"]) {
    await page.getByTestId("color-field").selectOption(f);
    await expect(page.getByTestId("legend")).toBeVisible();
    await page.waitForTimeout(400);
  }
  await page.getByTestId("color-field").selectOption("temperature");
  await expect(page.getByTestId("legend")).toContainText("Temperature");
  await page.getByTestId("time-slider").fill("3");
  await expect(page.getByTestId("legend")).toContainText(/t = \d/);
  expect(errors).toEqual([]);
});

test("changing inputs marks results stale; invalid inputs are rejected", async ({ page }) => {
  await open(page);
  await runAndWait(page);
  await page.getByTestId("slider-temperature_K").fill("900");
  await expect(page.getByTestId("stale-badge")).toBeVisible();
  const pf = page.getByTestId("pp-pressure_Pa");
  await pf.fill("999999");
  await pf.blur();
  await expect(pf).toHaveAttribute("title", /Must be between/);
});

test("pause / resume / stop controls act on a real running job", async ({ page }) => {
  await open(page);
  await page.getByTestId("tab-physics").click();
  await page.getByTestId("solver-n_time_steps").fill("1500");
  await page.getByTestId("solver-n_time_steps").blur();
  await page.getByTestId("tab-simulation").click();
  await page.getByTestId("run").click();
  await expect(page.getByTestId("run-state")).toContainText("running", { timeout: 30_000 });
  await page.getByTestId("pause").dispatchEvent("click");
  await expect(page.getByTestId("run-state")).toContainText("paused");
  await page.getByTestId("resume").dispatchEvent("click");
  await expect(page.getByTestId("run-state")).toContainText("running");
  await page.getByTestId("stop").dispatchEvent("click");
  await expect(page.getByTestId("run-state")).toContainText("cancelled", { timeout: 60_000 });
  await expect(page.getByTestId("restart")).toBeEnabled();
});

test("geometry tab: parametric edit regenerates hierarchy; horizontal orientation; bad input rejected", async ({ page }) => {
  await open(page);
  await page.getByTestId("tab-geometry").click();
  await page.getByTestId("geo-n_wafers").fill("4");
  await page.getByTestId("geo-n_wafers").blur();
  await page.getByTestId("tab-simulation").click();
  await expect(page.getByTestId("node-wafer_4")).toBeVisible();
  await expect(page.getByTestId("node-wafer_5")).toHaveCount(0);
  await page.getByTestId("tab-geometry").click();
  await page.getByTestId("orientation").selectOption("horizontal");
  await expect(page.getByTestId("component-table")).toBeVisible();
  await page.getByTestId("gen-mesh").click();
  await expect(page.getByTestId("mesh-stats")).toContainText("Nodes");
  await page.getByTestId("geo-pitch_m").fill("0.5");
  await page.getByTestId("geo-pitch_m").blur();
  await expect(page.getByTestId("geo-pitch_m")).toHaveAttribute("title", /Must be between/);
});

test("STL import adds a component that is rendered and listed", async ({ page }, info) => {
  await open(page);
  await page.getByTestId("tab-geometry").click();
  const stl = `solid t\nfacet normal 0 0 1\nouter loop\nvertex 0 0 0\nvertex 10 0 0\nvertex 0 10 0\nendloop\nendfacet\nfacet normal 0 0 1\nouter loop\nvertex 10 0 0\nvertex 10 10 0\nvertex 0 10 0\nendloop\nendfacet\nfacet normal 0 -1 0\nouter loop\nvertex 0 0 0\nvertex 10 0 0\nvertex 0 0 10\nendloop\nendfacet\nendsolid t\n`;
  await page.getByTestId("import-file").setInputFiles({ name: "part.stl", mimeType: "model/stl", buffer: Buffer.from(stl) });
  await expect(page.getByTestId("import-result")).toContainText("stl", { ignoreCase: true, timeout: 30_000 });
  await expect(page.getByTestId("component-table")).toContainText("part");
});

test("results, graphs and report pages work from a real run; project export link", async ({ page }) => {
  await open(page);
  await runAndWait(page);
  await page.getByTestId("tab-results").click();
  await expect(page.getByTestId("wafer-table").locator("tbody tr")).toHaveCount(6);
  await expect(page.getByTestId("diagnostics")).toContainText("Mass balance");
  await page.getByTestId("tab-graphs").click();
  await expect(page.locator('[data-testid="plot-sweep"]')).toHaveCount(0); // no sweep run yet
  await page.getByTestId("run-sweep").click();
  await expect(page.locator('[data-testid="plot-sweep"][data-rendered="1"]')).toBeVisible({ timeout: 240_000 });
  // regression: starting a sweep must not break the displayed results (temperature slice / convergence / no error banner)
  await expect(page.getByTestId("banner")).toHaveCount(0);
  await expect(page.locator('[data-testid="plot-temp"][data-rendered="1"]')).toBeVisible();
  await expect(page.locator('[data-testid="plot-convergence"][data-rendered="1"]')).toBeVisible();
  await page.getByTestId("tab-report").click();
  await expect(page.getByTestId("report-preview")).toBeVisible({ timeout: 30_000 });
  const dl = page.waitForEvent("download");
  await page.getByTestId("report-md").click();
  expect((await dl).suggestedFilename()).toMatch(/\.md$/);
  await page.getByTestId("settings").click();
  await expect(page.getByTestId("export")).toHaveAttribute("href", /export/);
  await page.getByTestId("save-as").click();
  await expect(page.getByTestId("project-msg")).toContainText("Saved");
});

test("reactor dropdown lists vertical and horizontal LPCVD models and switches", async ({ page }) => {
  await open(page);
  const sel = page.getByTestId("reactor-select");
  await expect(sel.locator("option")).toHaveCount(4);
  await expect(sel).toHaveValue("vertical_lpcvd_6");
  await sel.selectOption("horizontal_lpcvd_6");
  await expect(sel).toHaveValue("horizontal_lpcvd_6");
  await expect(page.getByTestId("node-wafer_6")).toBeVisible();
  await page.waitForTimeout(1500);
  expect((await colourfulPixels(page)).nonBg).toBeGreaterThan(500);
});
