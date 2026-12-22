import { expect, test } from "@playwright/test";
import { signInSlot } from "./sign-in-budget";

/*
 * Phase 8.1: a browser without WebGL. The 3D views are replaced by the flat illustration and the list of parts,
 * and every part's information stays reachable. Launch flags apply to this whole file (a separate browser).
 */
test.use({ launchOptions: { args: ["--disable-webgl", "--disable-webgl2", "--disable-3d-apis"] } });

test("without WebGL: flat illustration, list alternative, no model downloads", async ({ page }) => {
  const models: string[] = [];
  page.on("request", (r) => r.url().includes("/models/") && r.method() === "GET" && models.push(r.url()));
  await page.goto("/register");
  await page.getByLabel("Full name").fill("Flat Viewer");
  await page.getByLabel("Email").fill(`anat-nowebgl-${Date.now()}@example.org`);
  await page.getByLabel("Password", { exact: true }).fill("Correct-Horse-42");
  await page.getByLabel("Confirm password").fill("Correct-Horse-42");
  await page.getByRole("checkbox").check();
  await signInSlot();
  await page.getByRole("button", { name: "Create account" }).click();
  await expect(page).toHaveURL(/\/dashboard$/);
  expect(await page.evaluate(() => !!document.createElement("canvas").getContext("webgl"))).toBe(false);

  await page.goto("/body");
  await page.getByRole("button", { name: "3D view" }).click();
  await expect(page.getByText("3D is not available in this browser, so a flat illustration is shown.")).toBeVisible();
  await expect(page.locator("canvas")).toHaveCount(0);
  await page.getByRole("button", { name: "List view" }).click();
  await expect(page.getByRole("button", { name: "Lungs", exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Heart", exact: true }).click();
  await expect(page.getByRole("button", { name: "Heart", exact: true })).toHaveAttribute("aria-pressed", "true");

  await page.goto("/body/heart");
  await expect(page.getByRole("heading", { name: "Heart", exact: true })).toBeVisible();
  await expect(page.locator("canvas")).toHaveCount(0);
  expect(models, "no model files are downloaded without WebGL").toEqual([]);
});
