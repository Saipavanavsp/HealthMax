// @vitest-environment node
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import { LIGHT_MODE_AMBIENT, usesEnvironmentLighting } from "@/components/body-explorer/gpu";

/*
 * PR #1 CI (2026-11-24): with software WebGL, drei's <Environment> pre-filtered its cube map on the main thread in one
 * ~7 s task each time a canvas was created. The dashboard's canvas is re-created whenever the page is shown again, so
 * the page froze with stale data ("0% complete" after the profile was saved). Light quality must not use it.
 */
describe("3D lighting by quality", () => {
  it("uses image-based lighting only with a real GPU", () => {
    expect(usesEnvironmentLighting("high")).toBe(true);
    expect(usesEnvironmentLighting("light")).toBe(false);
    expect(LIGHT_MODE_AMBIENT).toBeGreaterThan(0);
  });

  it.each(["organ-scene.tsx", "body-scene.tsx"])("%s renders <Environment> only behind the quality check", (file) => {
    const src = readFileSync(join(process.cwd(), "components", "body-explorer", file), "utf8");
    const uses = src.match(/<Environment\b/g) ?? [];
    expect(uses.length).toBe(1);
    // The single <Environment> sits in the high-quality branch; light quality gets the ambient fill instead.
    expect(src).toMatch(/usesEnvironmentLighting\(quality\) \? \(\s*<Environment\b/);
    expect(src).toMatch(/<ambientLight intensity=\{LIGHT_MODE_AMBIENT\} \/>/);
  });
});
