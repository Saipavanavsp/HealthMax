import { defineConfig, devices } from "@playwright/test";

// E2E tests run against a running stack (docker compose up, or `npm run dev` + backend).
export default defineConfig({
  testDir: "./tests/e2e",
  // Screenshot comparisons have their own config (playwright.visual.config.ts, `npm run test:visual`).
  testIgnore: ["**/visual.spec.ts"],
  timeout: 30_000,
  retries: process.env.CI ? 1 : 0,
  // One shared local stack (one GPU): the agent workflow test keeps the LLM busy, which made parallel tests flaky.
  workers: Number(process.env.E2E_WORKERS ?? 1),
  reporter: process.env.CI ? [["list"], ["html", { open: "never" }]] : "list",
  use: {
    baseURL: process.env.E2E_BASE_URL ?? "http://localhost:3000",
    trace: "retain-on-failure",
  },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
});
