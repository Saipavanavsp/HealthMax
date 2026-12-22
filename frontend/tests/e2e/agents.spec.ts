import { expect, test } from "@playwright/test";
import { signInSlot } from "./sign-in-budget";

const password = "Correct-Horse-42";

// Runs against the Docker Compose stack: workflows execute in the backend's background pool and the pages poll.
test("AI assistant, execution trace, reports with bound approval, performance and history", async ({ page }) => {
  test.setTimeout(300_000); // the local LLM writes the overview and reviews it; first model load can take a while
  const email = `agents-${Date.now()}@example.org`;
  await page.goto("/register");
  await page.getByLabel("Full name").fill("Avery Agent");
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password", { exact: true }).fill(password);
  await page.getByLabel("Confirm password").fill(password);
  await page.getByRole("checkbox").check();
  await signInSlot();
  await page.getByRole("button", { name: "Create account" }).click();
  await expect(page).toHaveURL(/\/dashboard$/);

  await page.goto("/settings");
  await page.getByLabel(/Let AI features analyse my data/).check();
  await page.getByRole("button", { name: "Save profile" }).click();
  await expect(page.getByText("Profile saved.")).toBeVisible();

  await page.goto("/monitoring");
  await page.getByRole("combobox", { name: "Period", exact: true }).selectOption("90");
  await page.getByRole("button", { name: "Generate simulated data" }).click();
  await expect(page.getByText(/Created [\d,]+ simulated readings/)).toBeVisible({ timeout: 20_000 });

  // AI assistant: the request is classified, only the needed agents run, the safety agent reports its checks.
  await page.getByRole("link", { name: "AI assistant" }).click();
  await expect(page.getByText("They do not diagnose", { exact: false })).toBeVisible();
  await page.getByLabel("Your request").fill("Generate my weekly report");
  await page.getByRole("button", { name: "Send" }).click();
  await expect(page).toHaveURL(/conversation=/);
  await expect(page.getByText("Completed").first()).toBeVisible({ timeout: 240_000 });
  await expect(page.getByRole("region", { name: "Measurements" }).getByRole("listitem").first()).toBeVisible();
  await expect(page.getByRole("heading", { name: "Safety and validation" })).toBeVisible();
  await expect(page.getByText("Synthetic data").first()).toBeVisible();
  await expect(page.getByText("not performed").first()).toBeVisible();
  await expect(page.getByRole("list", { name: "Workflow steps" }).getByText("Health monitoring")).toBeVisible();

  // Execution trace: real timings and tool calls.
  await page.getByRole("link", { name: "Open the execution trace" }).first().click();
  await expect(page.getByRole("heading", { name: "Execution trace" }).first()).toBeVisible();
  await expect(page.getByRole("img", { name: /Timeline of \d+ steps/ })).toBeVisible();
  await expect(page.getByRole("cell", { name: /get_health_trends/ }).first()).toBeVisible();

  // Reports: recording to the record needs the patient's approval, bound to the exact content.
  await page.getByRole("link", { name: "Reports" }).click();
  await page.getByLabel("Report type").selectOption("weekly");
  await page.getByLabel(/Add it to the patient's record/).check();
  await page.getByRole("button", { name: "Generate report" }).click();
  await expect(page.getByRole("heading", { name: /Approval needed/ })).toBeVisible({ timeout: 240_000 });
  await expect(page.getByText("Draft, not released")).toBeVisible();
  await page.getByLabel("Note (optional)").fill("Checked against my own readings");
  await page.getByRole("button", { name: "Approve", exact: true }).click();
  await expect(page.getByText("Approved by a person")).toBeVisible({ timeout: 120_000 });

  await page.goto("/agents/approvals");
  await expect(page.getByText("Nothing waits for your approval")).toBeVisible();
  await page.getByRole("link", { name: "Performance", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Agent performance" })).toBeVisible();
  await expect(page.getByRole("table").first()).toBeVisible();
  await page.goto("/assistant/history");
  await expect(page.getByRole("link", { name: /Generate my weekly report/ })).toBeVisible();
});
