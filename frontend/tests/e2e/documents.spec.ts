import path from "node:path";
import { expect, test } from "@playwright/test";
import { signInSlot } from "./sign-in-budget";

const password = "Correct-Horse-42";
const zentara = path.join(__dirname, "fixtures", "zentara-fictional-test-protocol.pdf");
const brindle = path.join(__dirname, "fixtures", "brindle-fictional-clinic-letter.pdf"); // page 2 is a scan (OCR)

test("upload several PDFs, OCR, cited answers that open the page, follow-ups, search, honest refusals, deletion", async ({ page }) => {
  test.setTimeout(300_000); // first local-LLM answer may load the model into GPU memory
  const email = `docs-${Date.now()}@example.org`;
  await page.goto("/register");
  await page.getByLabel("Full name").fill("Dana Documents");
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password", { exact: true }).fill(password);
  await page.getByLabel("Confirm password").fill(password);
  await page.getByRole("checkbox").check();
  await signInSlot();
  await page.getByRole("button", { name: "Create account" }).click();
  await expect(page).toHaveURL(/\/dashboard$/);

  // Without AI consent, private uploads are not offered.
  await page.getByRole("link", { name: "Documents", exact: true }).click();
  await expect(page.getByText("AI analysis is turned off for your account")).toBeVisible();
  await expect(page.getByRole("form", { name: "Add documents" })).toHaveCount(0);

  await page.goto("/settings");
  await page.getByLabel(/Let AI features analyse my data/).check();
  await page.getByRole("button", { name: "Save profile" }).click();
  await expect(page.getByText("Profile saved.")).toBeVisible();

  // Two files at once, with per-file progress; processing runs in the background.
  await page.goto("/documents");
  const form = page.getByRole("form", { name: "Add documents" });
  await form.getByLabel("PDF files").setInputFiles([zentara, brindle]);
  await form.getByLabel(/Title for zentara/).fill("Zentara Test Protocol");
  await form.getByLabel(/Title for brindle/).fill("Brindle Clinic Letter");
  await form.getByRole("button", { name: /Upload 2 documents/ }).click();
  await expect(form.getByText("Uploaded; processing in the list")).toHaveCount(2, { timeout: 60_000 });
  await expect(page.locator("li").getByText("Ready", { exact: true })).toHaveCount(2, { timeout: 120_000 });
  await expect(page.getByText(/2 pages, 1 table/)).toBeVisible();
  await expect(page.getByText(/1 page read by OCR/)).toBeVisible();

  // Answerable question -> facts whose citation opens the exact page with the passage highlighted.
  await page.getByRole("listitem").filter({ hasText: "Zentara Test Protocol" }).getByRole("link", { name: "Ask about this" }).click();
  await expect(page.getByText("Started from one document.")).toBeVisible();
  await page.getByLabel("Your question").fill("What resting heart rate was considered typical in the programme?");
  await page.getByRole("button", { name: "Ask", exact: true }).click();
  const facts = page.getByRole("region", { name: /From the documents/ });
  await expect(facts).toContainText("55", { timeout: 180_000 });
  await expect(page.getByText("Page verified").first()).toBeVisible();

  // Follow-up in the same conversation.
  await expect(page.getByLabel("Your follow-up question")).toBeVisible();
  await page.getByLabel("Your follow-up question").fill("How long did they walk each time?");
  await page.getByRole("button", { name: "Ask", exact: true }).click();
  await expect(page.getByRole("heading", { name: "How long did they walk each time?" })).toBeVisible({ timeout: 180_000 });

  await page.getByRole("link", { name: /Zentara Test Protocol, page 1/ }).first().click();
  await expect(page).toHaveURL(/\/documents\/.+\/view\?page=1&source=/);
  await expect(page.getByText("Page 1 of 2")).toBeVisible();
  await expect(page.getByText("Text layer")).toBeVisible();
  await expect(page.locator("mark#cited-passage")).toBeVisible();
  await expect(page.getByRole("img", { name: /Page 1 of Zentara/ })).toBeVisible();

  // Question the documents cannot answer -> the fixed refusal, no invented answer.
  await page.goto("/knowledge");
  await page.getByLabel("Your question").fill("What is the recommended dose of metformin for type 2 diabetes?");
  await page.getByRole("button", { name: "Ask", exact: true }).click();
  await expect(page.getByText("The uploaded documents do not contain enough information to answer this question reliably.")).toBeVisible({ timeout: 180_000 });

  // Passage search finds the scanned page; the viewer shows it was read by OCR.
  await page.goto("/documents/search");
  await page.getByLabel("Search for").fill("Brindle clinic blood pressure review");
  await page.getByRole("button", { name: "Search", exact: true }).click();
  const hit = page.getByRole("link", { name: "Brindle Clinic Letter, page 2" }).first();
  await expect(hit).toBeVisible({ timeout: 30_000 });
  await expect(page.getByText(/not probabilities/)).toBeVisible();
  await hit.click();
  await expect(page.getByText(/mean word confidence \d+%/)).toBeVisible();

  // Delete one document: it and its index disappear.
  await page.goto("/documents");
  const row = page.getByRole("listitem").filter({ hasText: "Brindle Clinic Letter" });
  await row.getByRole("button", { name: "Delete", exact: true }).click();
  await row.getByRole("button", { name: "Delete permanently" }).click();
  await expect(page.getByRole("listitem").filter({ hasText: "Brindle Clinic Letter" })).toHaveCount(0, { timeout: 30_000 });
  await expect(page.locator("li").getByText("Ready", { exact: true })).toHaveCount(1);
});
