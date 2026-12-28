import { defineConfig, devices } from "@playwright/test";
import path from "node:path";

const port = process.env.SLOTAGENT_E2E_PORT ?? "3000";
const url = `http://127.0.0.1:${port}`;

export default defineConfig({
  testDir: "../tests",
  outputDir: "../test-results",
  fullyParallel: true,
  timeout: 60000,
  workers: 2,
  reporter: "list",
  use: { baseURL: url, trace: "retain-on-failure", ...(process.env.SLOTAGENT_E2E_CHROME === "1" ? { channel: "chrome" } : {}) },
  projects: [
    { name: "desktop", use: { ...devices["Desktop Chrome"] } },
    { name: "mobile", use: { ...devices["iPhone 13"], defaultBrowserType: "chromium" } },
  ],
  webServer: { command: `npm run dev -- --port ${port}`, cwd: path.resolve(__dirname, ".."), url,
    env: port === "3000" ? {} : { SLOTAGENT_E2E_DIST_DIR: `.next/e2e-${port}` }, reuseExistingServer: !process.env.CI, timeout: 120000 },
});
