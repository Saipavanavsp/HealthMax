import { expect, test, type Page } from "@playwright/test";
import { signInSlot } from "./sign-in-budget";

// Phase 7 Stage 10 regression gaps, against the real backend (no mocks): the professional dashboard, the polling
// fallback when the live stream is unavailable, printing a report, and access revocation. Two registrations only,
// so the suite stays under the backend's auth rate limit (which is not relaxed for tests).
const password = "Correct-Horse-42";

async function register(page: Page, name: string, email: string, role: "Patient" | "Healthcare professional") {
  await page.goto("/register");
  await page.getByLabel(new RegExp(`^${role}`)).check();
  await page.getByLabel("Full name").fill(name);
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password", { exact: true }).fill(password);
  await page.getByLabel("Confirm password").fill(password);
  await page.getByRole("checkbox").check();
  await signInSlot();
  await page.getByRole("button", { name: "Create account" }).click();
  await expect(page).toHaveURL(/\/dashboard$/);
}

test("professional dashboard, polling fallback without the live stream, printable report, access revocation", async ({ browser }) => {
  test.setTimeout(300_000); // one report with an overview written by the local LLM
  const stamp = Date.now();
  const proEmail = `reg-pro-${stamp}@example.org`;

  const proCtx = await browser.newContext();
  const pro = await proCtx.newPage();
  await register(pro, "Dr Pat Reviewer", proEmail, "Healthcare professional");

  // The patient's browser cannot reach the live stream at all: every page must fall back to polling.
  const pCtx = await browser.newContext();
  const page = await pCtx.newPage();
  let blocked = 0;
  await page.route("**/api/v1/stream**", (route) => { blocked += 1; return route.abort(); });
  await register(page, "Jordan Regression", `reg-p-${stamp}@example.org`, "Patient");
  await expect(page.getByText("Live updates are reconnecting.")).toBeVisible({ timeout: 15_000 });

  await page.goto("/settings");
  await page.getByLabel(/Let AI features analyse my data/).check();
  await page.getByRole("button", { name: "Save profile" }).click();
  await expect(page.getByText("Profile saved.")).toBeVisible();
  await page.getByLabel("Their account email").fill(proEmail);
  await page.getByLabel("Role").selectOption("healthcare_professional");
  await page.getByRole("button", { name: "Give access" }).click();
  await expect(page.getByText("Access granted.")).toBeVisible();

  await page.goto("/monitoring");
  await page.getByRole("button", { name: "Generate simulated data" }).click();
  await expect(page.getByText(/Created [\d,]+ simulated readings/)).toBeVisible({ timeout: 20_000 });

  // Professional dashboard: the care summary lists the patient who shared data; the care centre links to them.
  await pro.goto("/dashboard");
  await expect(pro.getByRole("heading", { name: "Care centre" })).toBeVisible();
  await pro.goto("/care");
  const card = pro.getByRole("listitem").filter({ has: pro.getByRole("heading", { name: "Jordan Regression" }) });
  await expect(card).toBeVisible();
  await expect(card.getByText(/simulated data/)).toBeVisible();
  await card.getByRole("link", { name: "Readings" }).click();
  await expect(pro).toHaveURL(/\/monitoring\?patient=/);
  const patientUrl = pro.url();

  // Report generated while the stream is blocked: progress arrives by polling only.
  await page.goto("/reports");
  await page.getByLabel("Report type").selectOption("weekly");
  await page.getByRole("button", { name: "Generate report" }).click();
  await expect(page.getByText("Completed").first()).toBeVisible({ timeout: 240_000 });
  expect(blocked, "the live stream was attempted and refused").toBeGreaterThan(0);

  // Print: open the stored report, switch to print media, and render a PDF.
  await page.reload();
  await page.getByRole("button", { name: /Weekly/ }).first().click();
  const printButton = page.getByRole("button", { name: "Print or save as PDF" });
  await expect(printButton).toBeVisible();
  await expect(page.getByText(/Content fingerprint [0-9a-f]{12}/)).toBeVisible();
  await page.emulateMedia({ media: "print" });
  await expect(printButton).toBeHidden();
  await expect(page.getByRole("complementary", { name: "Main navigation" })).toBeHidden();
  await expect(page.getByText(/Content fingerprint/)).toBeVisible();
  const pdf = await page.pdf({ format: "A4" });
  expect(pdf.subarray(0, 5).toString()).toBe("%PDF-");
  expect(pdf.length).toBeGreaterThan(10_000);
  await page.emulateMedia({ media: "screen" });

  // Access revocation: the patient removes the professional, who immediately loses the patient.
  await page.goto("/settings");
  await page.getByRole("button", { name: "Remove access" }).click();
  await expect(page.getByText("Nobody else can see your data")).toBeVisible();
  await pro.goto("/care");
  await expect(pro.getByText("No patients have shared data with you yet")).toBeVisible();
  await pro.goto(patientUrl);
  await expect(pro.getByText("Jordan Regression")).toHaveCount(0);

  await proCtx.close();
  await pCtx.close();
});
