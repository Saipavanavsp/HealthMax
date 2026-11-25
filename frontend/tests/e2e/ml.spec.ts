import { expect, test } from "@playwright/test";
import { signInSlot } from "./sign-in-budget";

const password = "Correct-Horse-42";

test("ML features: consent gate, activity recognition, fall-like event review, unusual changes", async ({ page }) => {
  const email = `ml-${Date.now()}@example.org`;
  await page.goto("/register");
  await page.getByLabel("Full name").fill("Sam Sensor");
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password", { exact: true }).fill(password);
  await page.getByLabel("Confirm password").fill(password);
  await page.getByRole("checkbox").check();
  await signInSlot();
  await page.getByRole("button", { name: "Create account" }).click();
  await expect(page).toHaveURL(/\/dashboard$/);
  await expect(page.getByText("No unusual-change analysis has been run yet.")).toBeVisible();

  // Consent is off by default -> activity recognition is gated.
  await page.getByRole("link", { name: "Activity recognition" }).click();
  await expect(page.getByText("AI analysis is turned off for your account")).toBeVisible();
  await expect(page.getByRole("button", { name: "Recognise activities" })).toHaveCount(0);
  // The model card shows evaluated numbers from the installed model's metadata.
  await expect(page.getByText("Accuracy on unseen people")).toBeVisible();

  // Turn consent on.
  await page.goto("/settings");
  await page.getByLabel(/Let AI features analyse my data/).check();
  await page.getByRole("button", { name: "Save profile" }).click();
  await expect(page.getByText("Profile saved.")).toBeVisible();

  // Activity recognition on a real public-dataset recording of an unseen participant.
  await page.goto("/activity");
  await page.getByRole("button", { name: "Recognise activities" }).click();
  await expect(page.getByText("Agreement with the dataset's labels")).toBeVisible({ timeout: 20_000 });
  await page.getByRole("button", { name: "Table", exact: true }).click();
  await expect(page.getByRole("columnheader", { name: "Dataset label" })).toBeVisible();
  await expect(page.getByText(/Public dataset/).first()).toBeVisible();

  // Fall-like events: run a synthetic fall window, then review it as a false alarm.
  await page.goto("/fall-detection");
  await expect(page.getByText("This is an experimental detector, not a medical alarm.", { exact: false })).toBeVisible();
  await page.getByLabel("Recording").selectOption("synthetic-fall_forward");
  await page.getByRole("button", { name: "Check for fall-like events" }).click();
  await expect(page.getByText("Fall-like pattern").first()).toBeVisible({ timeout: 20_000 });
  await expect(page.getByText(/Present:/).first()).toBeVisible();
  await expect(page.getByText("Needs review").first()).toBeVisible();
  await page.getByLabel("Note (optional)").first().fill("Demo recording, not a real event");
  await page.getByRole("button", { name: "Mark as false alarm" }).first().click();
  await expect(page.getByText("False alarm").first()).toBeVisible();

  // Unusual changes on simulated data: the planted episode is found and explained.
  await page.goto("/monitoring");
  await page.getByRole("combobox", { name: "Period", exact: true }).selectOption("90");
  await page.getByRole("button", { name: "Generate simulated data" }).click();
  await expect(page.getByText(/Created [\d,]+ simulated readings/)).toBeVisible({ timeout: 20_000 });
  await page.goto("/anomalies");
  await page.getByRole("button", { name: "Analyse" }).click();
  await expect(page.getByText("This analysis includes simulated demonstration data.").first()).toBeVisible({
    timeout: 20_000,
  });
  await expect(page.getByText(/than your usual/).first()).toBeVisible();
  await expect(page.getByText("Unusual", { exact: true }).first()).toBeVisible();

  await page.goto("/dashboard");
  await expect(page.getByText(/unusual days? between/)).toBeVisible();

  // Model performance: per-class results and a confusion matrix read from the installed model.
  await page.getByRole("link", { name: "Model performance" }).click();
  await expect(page.getByRole("heading", { name: "Model performance" })).toBeVisible();
  await expect(page.getByRole("table", { name: /test windows/ })).toBeVisible();
  await expect(page.getByRole("rowheader", { name: "Lying" }).first()).toBeVisible();
  await expect(page.getByText("Public research data").first()).toBeVisible();
  await page.getByRole("radio", { name: "Fall-like event detection" }).click();
  await expect(page.getByRole("heading", { name: "Alarms by activity" })).toBeVisible();
  await page.getByRole("radio", { name: "Unusual-change detection" }).click();
  await expect(page.getByRole("heading", { name: "Planted-episode test" })).toBeVisible();
  await expect(page.getByText("Simulated data").first()).toBeVisible();

  // Model evaluation: baselines compared with the model in use.
  await page.getByRole("link", { name: "Model evaluation" }).click();
  await expect(page.getByRole("rowheader", { name: /Random forest \(baseline\)/ })).toBeVisible();
  await expect(page.getByRole("rowheader", { name: /Threshold rules \(baseline\)/ }).first()).toBeVisible();
  await expect(page.getByRole("heading", { name: "Fixed 6-second windows" })).toBeVisible();
  await expect(page.getByRole("rowheader", { name: /Combined decision/ })).toBeVisible();
  await expect(page.getByText(/not clinical validation/)).toBeVisible();
});
