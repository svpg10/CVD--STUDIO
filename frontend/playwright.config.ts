import { defineConfig } from "@playwright/test";
export default defineConfig({
  testDir: "e2e",
  timeout: 300_000,
  expect: { timeout: 20_000 },
  fullyParallel: false,
  workers: 1,
  use: { baseURL: "http://127.0.0.1:8000", headless: true, viewport: { width: 1600, height: 1000 },
         launchOptions: { ...(process.env.CVD_CHROMIUM ? { executablePath: process.env.CVD_CHROMIUM } : {}), args: ["--use-gl=swiftshader", "--enable-webgl", "--ignore-gpu-blocklist", "--enable-unsafe-swiftshader"] } },
  // One server: the build is copied into the backend, which serves UI and API on :8000.
  webServer: { command: "npm run build && cd ../backend && CVD_DATA_DIR=/tmp/cvd-e2e-data python3 -m uvicorn cvdstudio.api:app --port 8000", url: "http://127.0.0.1:8000/api/health", reuseExistingServer: true, timeout: 300_000 },
});
