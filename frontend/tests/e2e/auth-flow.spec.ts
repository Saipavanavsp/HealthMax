import { expect, test } from "@playwright/test";
import { signInSlot } from "./sign-in-budget";

const password = "Correct-Horse-42";

test("register, edit profile, sign out, sign back in", async ({ page }) => {
  const email = `e2e-${Date.now()}@example.org`;

  await page.goto("/");
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  await expect(page.getByText("Simulated signal, shown for illustration only.")).toBeVisible();

  await page.getByRole("link", { name: "Create account" }).click();
  await page.getByLabel("Full name").fill("Avery Example");
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password", { exact: true }).fill(password);
  await page.getByLabel("Confirm password").fill(password);
  await page.getByRole("checkbox").check();
  await signInSlot();
  await page.getByRole("button", { name: "Create account" }).click();

  await expect(page).toHaveURL(/\/dashboard$/);
  await expect(page.getByRole("heading", { name: /Avery/ })).toBeVisible();
  await expect(page.getByText("0%")).toBeVisible();

  // Reload: session is restored from the HttpOnly refresh cookie.
  await page.reload();
  await expect(page.getByRole("heading", { name: /Avery/ })).toBeVisible();

  await page.getByRole("link", { name: "Edit profile" }).click();
  await expect(page).toHaveURL(/\/settings$/);
  await page.getByLabel("Height (cm)").fill("171");
  await page.getByLabel("Date of birth").fill("1988-04-12");
  await page.getByRole("button", { name: "Save profile" }).click();
  await expect(page.getByText("Profile saved.")).toBeVisible();

  await page.getByRole("link", { name: "Dashboard" }).click();
  await expect(page.getByText("67%")).toBeVisible();
  // Admin area is not offered to patients.
  await expect(page.getByRole("link", { name: "Administration" })).toHaveCount(0);

  await page.getByRole("button", { name: "Sign out" }).click();
  await expect(page).toHaveURL(/\/login$/);
  await page.goto("/dashboard");
  await expect(page).toHaveURL(/\/login$/);

  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill("Wrong-password-1");
  await signInSlot();
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("form", { name: "Sign in" }).getByRole("alert")).toHaveText(
    "Invalid email or password.",
  );

  await page.getByLabel("Password").fill(password);
  await signInSlot();
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page).toHaveURL(/\/dashboard$/);
});
