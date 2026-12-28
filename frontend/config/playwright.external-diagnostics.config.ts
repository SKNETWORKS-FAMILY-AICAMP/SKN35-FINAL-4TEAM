import { defineConfig, devices } from "@playwright/test";
import path from "node:path";

const frontend = path.resolve(__dirname, "..");
const backend = path.resolve(frontend, "../backend");
const python = process.env.SLOTAGENT_DIAGNOSTIC_PYTHON ?? "python";
const executablePath = process.env.SLOTAGENT_CHROMIUM_PATH;
const fixtureBase = "http://127.0.0.1:18011";
const apiBase = "http://127.0.0.1:18012";

// This suite runs an isolated loopback-only fixture, no real agent credentials or model calls.
process.env.SLOTAGENT_LIVE_DIAGNOSTIC_UI = "1";

export default defineConfig({
  testDir: "../tests",
  testMatch: "external-api-diagnostics.spec.ts",
  outputDir: "../test-results",
  timeout: 60000,
  workers: 1,
  reporter: "list",
  use: {
    baseURL: "http://127.0.0.1:13031",
    trace: "retain-on-failure",
    launchOptions: executablePath ? { executablePath } : undefined,
  },
  projects: [
    { name: "desktop", use: { ...devices["Desktop Chrome"] } },
    { name: "mobile", use: { ...devices["iPhone 13"], defaultBrowserType: "chromium" } },
  ],
  webServer: [
    {
      command: `"${python}" -m uvicorn --app-dir tests external_api_v1_fixture:app --host 127.0.0.1 --port 18011`,
      cwd: backend,
      port: 18011,
      env: { PYTHONPATH: path.join(backend, "src") },
      reuseExistingServer: false,
      timeout: 30000,
    },
    {
      command: `"${python}" -m uvicorn --factory slotagent.api.eng_app:create_app --host 127.0.0.1 --port 18012`,
      cwd: backend,
      port: 18012,
      env: {
        PYTHONPATH: path.join(backend, "src"),
        SLOTAGENT_BASIC_DIAGNOSTIC_MODE: "local_demo",
        SLOTAGENT_BASIC_DIAGNOSTIC_ENDPOINT: `${fixtureBase}/v1/agent`,
        SLOTAGENT_BASIC_DIAGNOSTIC_KEY: "slotagent-local-test",
        SLOTAGENT_BASIC_DIAGNOSTIC_B_MODE: "local_demo",
        SLOTAGENT_BASIC_DIAGNOSTIC_B_ENDPOINT: `${fixtureBase}/v1/agent/variant`,
        SLOTAGENT_BASIC_DIAGNOSTIC_B_KEY: "slotagent-local-test",
      },
      reuseExistingServer: false,
      timeout: 30000,
    },
    {
      command: "npm run dev -- --port 13031",
      cwd: frontend,
      port: 13031,
      env: { SLOTAGENT_API: apiBase, NEXT_TELEMETRY_DISABLED: "1" },
      reuseExistingServer: false,
      timeout: 120000,
    },
  ],
});
