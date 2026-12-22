import { expect, test, type Page } from "@playwright/test";
import { signInSlot } from "./sign-in-budget";

const password = "Correct-Horse-42";

async function register(page: Page, name: string, email: string, role: "Patient" | "Caregiver") {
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

test("patient records, imports and simulates data; caregiver sees it read-only", async ({ browser }) => {
  const stamp = Date.now();
  const patientEmail = `mon-p-${stamp}@example.org`;
  const caregiverEmail = `mon-c-${stamp}@example.org`;

  const caregiverCtx = await browser.newContext();
  const cg = await caregiverCtx.newPage();
  await register(cg, "Casey Carer", caregiverEmail, "Caregiver");

  const patientCtx = await browser.newContext();
  const page = await patientCtx.newPage();
  await register(page, "Morgan Patient", patientEmail, "Patient");
  await expect(page.getByText("No measurements recorded yet")).toBeVisible();

  // Manual entry
  await page.getByRole("link", { name: "Health monitoring" }).click();
  await expect(page.getByRole("heading", { name: "Health monitoring" })).toBeVisible();
  const form = page.getByRole("form", { name: "Add a reading" });
  await form.getByLabel("Value").fill("74");
  await form.getByRole("button", { name: "Save reading" }).click();
  await expect(form.getByText("Reading saved.")).toBeVisible();
  await expect(page.getByRole("cell", { name: /74 bpm/ })).toBeVisible();
  await expect(page.getByText("Entered", { exact: true }).first()).toBeVisible();

  // CSV import with one bad row
  const day = new Date(Date.now() - 86_400_000).toISOString().slice(0, 10);
  const csv = `measured_at,metric_type,value,unit\n${day}T08:00:00Z,heart_rate,68,bpm\n${day}T09:00:00Z,heart_rate,lots,bpm\n`;
  const importForm = page.getByRole("form", { name: "Import CSV" });
  await importForm.getByLabel(/CSV file/).setInputFiles({ name: "readings.csv", mimeType: "text/csv", buffer: Buffer.from(csv) });
  await importForm.getByRole("button", { name: "Import file" }).click();
  await expect(importForm.getByText("Imported 1 of 2 rows. 1 could not be read.")).toBeVisible();
  await expect(importForm.getByText("Row 3: value is not a number")).toBeVisible();

  // Simulated data is labelled
  await page.getByRole("button", { name: "Generate simulated data" }).click();
  await expect(page.getByText(/Created [\d,]+ simulated readings/)).toBeVisible();
  await expect(page.getByText(/This period includes simulated demonstration data/)).toBeVisible();
  await page.getByRole("button", { name: "Table" }).click();
  await expect(page.getByRole("columnheader", { name: "Average (bpm)" })).toBeVisible();

  // Share with the caregiver
  await page.goto("/settings");
  await page.getByLabel("Their account email").fill(caregiverEmail);
  await page.getByRole("button", { name: "Give access" }).click();
  await expect(page.getByText("Access granted.")).toBeVisible();

  // Caregiver: can view, cannot add readings
  await cg.reload();
  await cg.getByRole("link", { name: "Morgan Patient" }).click();
  await expect(cg).toHaveURL(/\/monitoring\?patient=/);
  await expect(cg.getByText("Readings Morgan Patient has shared with you.")).toBeVisible();
  await expect(cg.getByText(/This period includes simulated demonstration data/)).toBeVisible();
  await expect(cg.getByRole("form", { name: "Add a reading" })).toHaveCount(0);
  await expect(cg.getByRole("form", { name: "Import CSV" })).toHaveCount(0);

  await caregiverCtx.close();
  await patientCtx.close();
});
