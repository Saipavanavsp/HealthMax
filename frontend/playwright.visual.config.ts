import { defineConfig } from "@playwright/test";
import base from "./playwright.config";

// Visual regression (Phase 8). Run with `npm run test:visual` against a running stack; update baselines with
// `npm run test:visual -- --update-snapshots` after an intended design change. Baselines are kept per platform
// because font rendering differs between operating systems; CI does not run this suite until Linux baselines
// are recorded there (see docs/phase8-visual-regression.md).
export default defineConfig({
  ...base,
  testIgnore: [],
  testMatch: "visual.spec.ts",
  snapshotPathTemplate: "{testDir}/__screenshots__/{platform}/{arg}{ext}",
  expect: {
    // threshold: per-pixel colour tolerance (0 strict, 1 lax; the default 0.2 let a background tint through).
    // maxDiffPixels: an absolute budget for antialiasing noise. A ratio (1 % of the image) was too loose on long
    // full-page shots: one recoloured button is ~0.1 % of the dashboard and passed. See phase8-visual-regression.md.
    toHaveScreenshot: { threshold: 0.05, maxDiffPixels: 150, animations: "disabled", caret: "hide", scale: "css" },
  },
  timeout: 120_000,
  retries: 0,
});
