import { expect, test, type Locator, type Page } from "@playwright/test";
import { signInSlot } from "./sign-in-budget";

/*
 * Visual regression for the main screens (Phase 8), against the real backend.
 *
 * Every run registers a new patient with no readings, so the pages show the same content each time: empty
 * states, the welcome screens and the shell. Text that changes between runs (the greeting, dates and times,
 * the generated e-mail) is replaced with fixed text before each comparison, and the 3D canvas is masked
 * (WebGL output differs between GPUs and drivers). Data-filled screens are covered by the functional specs.
 */

const password = "Correct-Horse-42";

async function register(page: Page) {
  await page.goto("/register");
  await page.getByLabel("Full name").fill("Visual Tester");
  await page.getByLabel("Email").fill(`visual-${Date.now()}@example.org`);
  await page.getByLabel("Password", { exact: true }).fill(password);
  await page.getByLabel("Confirm password").fill(password);
  await page.getByRole("checkbox").check();
  await signInSlot();
  await page.getByRole("button", { name: "Create account" }).click();
  await expect(page).toHaveURL(/\/dashboard$/);
}

/** Masked area: the 3D canvas (GPU-dependent output). */
function masks(page: Page): Locator[] {
  return [page.locator("canvas")];
}

/**
 * Replaces text that changes between runs (times, the greeting, the generated e-mail) with fixed text.
 * Masking it is not enough: "3:29 PM" and "10:43 AM" have different widths, so the masks themselves differ.
 */
async function normalise(page: Page) {
  await page.evaluate(() => {
    document.querySelectorAll("time").forEach((t) => (t.textContent = "Jan 1, 2026, 9:00 AM"));
    const greeting = document.getElementById("welcome-heading");
    if (greeting) greeting.textContent = "Good morning, Visual";
    // React renders "Data last loaded {date}." as several text nodes, so rewrite the whole element.
    document.querySelectorAll("p, span").forEach((e) => {
      if (/^Data last loaded/.test(e.textContent ?? "")) e.textContent = "Data last loaded Jan 1, 2026, 9:00 AM.";
    });
    const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
    for (let n = walker.nextNode(); n; n = walker.nextNode()) {
      const v = n.nodeValue ?? "";
      const next = v
        .replace(/visual-\d+@example\.org/g, "visual@example.org")
        .replace(/\b\d+ (min|h|days) ago\b/g, "1 h ago");
      if (next !== v) n.nodeValue = next;
    }
    document.querySelectorAll<HTMLInputElement>("input").forEach((i) => {
      if (/visual-\d+@example\.org/.test(i.value)) i.value = "visual@example.org";
      if (i.type === "datetime-local" && i.value) i.value = "2026-01-01T09:00"; // "Taken at" defaults to now
    });
    // Settings, signed-in devices: "Signed in <time>, from <address>. Expires <time>."
    document.querySelectorAll("p, span").forEach((e) => {
      if (/^Signed in .*(from|Expires)/.test(e.textContent ?? "")) e.textContent = "Signed in Jan 1, 2026, 9:00 AM, from 127.0.0.1. Expires Jan 8, 2026, 9:00 AM.";
    });
  });
}

async function shot(page: Page, name: string, opts: { fullPage?: boolean } = {}) {
  // Let lazy chunks, charts and the 3D placeholder settle; the live stream keeps the network busy.
  await page.waitForTimeout(2500);
  // Self-check: VISUAL_SELF_CHECK_CSS="<css>" injects a deliberate change; the comparison must then fail.
  // The development server's overlay badge does not exist in production builds: hide it so baselines match both.
  await page.addStyleTag({ content: "nextjs-portal{display:none !important}" });
  if (process.env.VISUAL_SELF_CHECK_CSS) await page.addStyleTag({ content: process.env.VISUAL_SELF_CHECK_CSS });
  await normalise(page);
  await expect(page).toHaveScreenshot(`${name}.png`, { fullPage: opts.fullPage ?? true, mask: masks(page) });
}

test.describe("signed out", () => {
  test.use({ viewport: { width: 1440, height: 900 }, colorScheme: "light", reducedMotion: "reduce" });
  for (const path of ["/login", "/register"]) {
    test(`${path} (desktop)`, async ({ page }) => {
      await page.goto(path);
      await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
      await shot(page, `public${path.replace("/", "-")}`);
    });
  }
});

test.describe("patient, desktop", () => {
  test.use({ viewport: { width: 1440, height: 900 }, colorScheme: "light", reducedMotion: "reduce" });
  test("main screens", async ({ page }) => {
    await register(page);
    const screens: [string, string, () => Promise<void>][] = [
      ["/dashboard", "dashboard", async () => { await expect(page.getByText("Latest measurements")).toBeVisible(); }],
      ["/monitoring", "monitoring", async () => { await expect(page.getByRole("heading", { name: "Health monitoring" })).toBeVisible(); }],
      ["/body", "body-explorer", async () => { await expect(page.getByRole("heading", { name: "All body parts" })).toBeVisible(); }],
      ["/assistant", "assistant", async () => { await expect(page.getByRole("heading", { name: "What would you like to know?" })).toBeVisible(); }],
      ["/documents", "documents", async () => { await expect(page.getByRole("heading", { name: "Documents" })).toBeVisible(); }],
      ["/reports", "reports", async () => { await expect(page.getByText("Generate or choose a report")).toBeVisible(); }],
      ["/notifications", "notifications", async () => { await expect(page.getByRole("heading", { name: "Notifications" }).first()).toBeVisible(); }],
      ["/settings", "settings", async () => { await expect(page.getByRole("heading", { name: "Settings" })).toBeVisible(); }],
    ];
    for (const [path, name, ready] of screens) {
      await page.goto(path);
      await ready();
      await shot(page, `desktop-${name}`);
    }
  });

  test("dark theme", async ({ page }) => {
    await register(page);
    await page.getByRole("button", { name: "Switch to dark theme" }).click();
    for (const [path, name] of [["/dashboard", "dashboard"], ["/monitoring", "monitoring"]] as const) {
      await page.goto(path);
      await expect(page.locator("main h1").first()).toBeVisible();
      await shot(page, `dark-${name}`);
    }
  });

  test("pinned sidebar", async ({ page }) => {
    await register(page);
    await page.getByRole("button", { name: "Keep sidebar open" }).click();
    // Only the navigation: the page beside it reflows when the sidebar widens, and the dashboard's trend panel
    // can settle a few pixels differently from run to run (see docs/phase8-visual-regression.md).
    await page.waitForTimeout(2500);
    await page.addStyleTag({ content: "nextjs-portal{display:none !important}" });
    if (process.env.VISUAL_SELF_CHECK_CSS) await page.addStyleTag({ content: process.env.VISUAL_SELF_CHECK_CSS });
    await normalise(page);
    await expect(page.getByRole("complementary", { name: "Main navigation" })).toHaveScreenshot("desktop-sidebar-pinned.png");
  });
});

test.describe("patient, phone", () => {
  test.use({ viewport: { width: 390, height: 844 }, colorScheme: "light", reducedMotion: "reduce", isMobile: true, hasTouch: true });
  test("main screens and drawer", async ({ page }) => {
    await register(page);
    for (const [path, name] of [["/dashboard", "dashboard"], ["/assistant", "assistant"], ["/monitoring", "monitoring"]] as const) {
      await page.goto(path);
      await expect(page.locator("main h1").first()).toBeVisible();
      await shot(page, `phone-${name}`);
    }
    await page.getByRole("button", { name: "Open navigation" }).click();
    await expect(page.getByRole("link", { name: "Health monitoring" })).toBeVisible();
    await shot(page, "phone-drawer", { fullPage: false });
  });
});
