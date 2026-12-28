import fs from "node:fs";
import path from "node:path";
import { expect, test, type Page } from "./fixtures";
import { signInSlot } from "./sign-in-budget";

const password = "Correct-Horse-42";
const SESSION = path.join("test-results", "p6-patient-session.json");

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

async function addReading(page: Page, value: string, minutesAgo = 0) {
  await page.goto("/monitoring");
  const form = page.getByRole("form", { name: "Add a reading" });
  await form.getByLabel("Value").fill(value);
  if (minutesAgo) {
    const d = new Date(Date.now() - minutesAgo * 60_000);
    const local = new Date(d.getTime() - d.getTimezoneOffset() * 60_000).toISOString().slice(0, 16);
    await form.getByLabel("Taken at").fill(local);
  }
  await form.getByRole("button", { name: "Save reading" }).click();
  await expect(form.getByText("Reading saved.")).toBeVisible();
}

// Live updates go through the Next.js proxy to the backend's Server-Sent Events stream.
test("live notifications, caregiver centre updates without reload, notification centre", async ({ browser }) => {
  test.setTimeout(120_000);
  const stamp = Date.now();
  const cgEmail = `p6-c-${stamp}@example.org`;
  const cgCtx = await browser.newContext();
  const cg = await cgCtx.newPage();
  await register(cg, "Casey Carer", cgEmail, "Caregiver");

  const pCtx = await browser.newContext();
  const page = await pCtx.newPage();
  await register(page, "Robin Patient", `p6-p-${stamp}@example.org`, "Patient");
  await expect(page.getByRole("heading", { name: "Today" })).toBeVisible();
  await page.goto("/settings");
  await page.getByLabel("Their account email").fill(cgEmail);
  await page.getByRole("button", { name: "Give access" }).click();
  await expect(page.getByText("Access granted.")).toBeVisible();

  // Caregiver keeps the care centre open; the patient records a high heart rate.
  await cg.getByRole("link", { name: "Care centre", exact: true }).click();
  const card = cg.getByRole("listitem").filter({ has: cg.getByRole("heading", { name: "Robin Patient" }) });
  await expect(card.getByText("No readings yet")).toBeVisible();
  await expect(cg.getByText("Updates as new readings arrive.")).toBeVisible({ timeout: 15_000 });

  await addReading(page, "150");
  await expect(page.getByRole("link", { name: /Notifications: 1 unread/ })).toBeVisible({ timeout: 15_000 });

  // No reload on the caregiver side: the live stream refreshes the card and the bell.
  await expect(card.getByText("1 reading outside thresholds in the last 24 hours")).toBeVisible({ timeout: 15_000 });
  await expect(card.getByText("New readings arrived while this page was open.")).toBeVisible();
  await expect(cg.getByRole("link", { name: /Notifications: 1 unread/ })).toBeVisible();
  await card.getByRole("link", { name: "Readings" }).click();
  await expect(cg).toHaveURL(/\/monitoring\?patient=/);

  // Notification centre: the alert, its wording, mark all read.
  await page.getByRole("link", { name: /Notifications: 1 unread/ }).click();
  await expect(page.getByRole("link", { name: "Heart rate above threshold" })).toBeVisible();
  await expect(page.getByText(/1 heart rate reading on .* above the upper threshold of 110 bpm\. This is a highlight, not a diagnosis\./)).toBeVisible();
  await page.getByRole("button", { name: "Mark all read" }).click();
  await expect(page.getByRole("link", { name: /Notifications: 0 unread/ })).toBeVisible();

  // Preferences: turning threshold alerts off stops new ones.
  await page.getByLabel("Readings outside thresholds").uncheck();
  await expect(page.getByLabel("Readings outside thresholds")).not.toBeChecked();
  await expect(page.getByRole("status").filter({ hasText: "Saved." })).toBeVisible();
  await addReading(page, "155", 3);
  await page.goto("/notifications");
  await expect(page.getByText("0 unread")).toBeVisible();
  await page.getByLabel("Readings outside thresholds").check();

  // Keep the patient's session (refresh cookie) for the phone-layout test: one registration fewer, which keeps
  // the whole suite under the backend's auth rate limit (10 registrations per minute per IP).
  await pCtx.storageState({ path: SESSION });
  await cgCtx.close();
  await pCtx.close();
});

test("main pages fit a phone screen", async ({ browser }) => {
  test.setTimeout(90_000);
  const reuse = fs.existsSync(SESSION);
  const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true,
                                         storageState: reuse ? SESSION : undefined });
  const page = await ctx.newPage();
  const cspViolations: string[] = [];
  page.on("console", (m) => { if (/Content Security Policy|Refused to/.test(m.text())) cspViolations.push(m.text()); });
  if (!reuse) await register(page, "Sam Small", `p6-m-${Date.now()}@example.org`, "Patient");
  for (const path of ["/dashboard", "/assistant", "/monitoring", "/reports", "/notifications", "/agents", "/documents", "/settings"]) {
    await page.goto(path);
    // Each load restores the session with a refresh that fixtures.ts may hold back until the per-minute budget has
    // room (up to a minute); the test timeout grows by that wait, so this check may wait as long.
    await expect(page.locator("main h1")).toBeVisible({ timeout: 65_000 });
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
    expect(overflow, `horizontal overflow on ${path}`).toBeLessThanOrEqual(1);
  }
  expect(cspViolations, "Content-Security-Policy violations").toEqual([]);
  await expect(page.getByRole("link", { name: /Notifications: \d+ unread/ })).toBeVisible();
  await page.getByRole("button", { name: "Open navigation" }).click();
  await expect(page.getByRole("link", { name: "AI assistant" })).toBeVisible();
  await ctx.close();
});
