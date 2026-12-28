import { readFileSync } from "node:fs";
import { expect, test, type BrowserContext, type Frame, type Page, type Request } from "@playwright/test";
import { signInSlot } from "./sign-in-budget";

/*
 * Phase 8.1: anatomical 3D models in the body explorer, the dashboard stage and the organ pages, against the real
 * backend. Model state is read from `data-model-status` on each 3D view and the camera distance from
 * `data-camera-distance` on the canvas, so nothing depends on WebGL pixels.
 *
 * One account and one page serve every test in this file, run in order. Signing up also signs in, and the backend
 * allows 10 sign-ins a minute per address: a new account per test (14 here) used them up and made the next spec
 * file's sign-in fail with "Too many requests". A saved session cannot be shared across browser contexts either,
 * because refresh tokens rotate and a reused one is treated as theft.
 */

test.describe.configure({ mode: "serial" });

const password = "Correct-Horse-42";
// Only parts HealthMax tracks (brain, liver, stomach and kidneys were removed).
const ORGANS = ["heart", "lungs", "legs"] as const;
const PART_LABELS = ["Heart", "Lungs", "Legs and muscles"];
// Known messages that are not application errors: the development server's navigation-validation notice, and
// a deprecation warning that @react-three/fiber 9 triggers on three r187 by creating a THREE.Clock (library-side;
// it goes away with a fiber release that uses THREE.Timer). Any other three.js or React warning or error fails.
const IGNORED_CONSOLE = /instant navigation|Download the React DevTools|^THREE\.Clock: This module has been deprecated/;
const DESKTOP = { width: 1280, height: 720 };

let context: BrowserContext;
let page: Page;

test.beforeAll(async ({ browser }) => {
  context = await browser.newContext({ viewport: DESKTOP });
  page = await context.newPage();
  await page.goto("/register");
  await page.getByLabel("Full name").fill("Ana Tomy");
  await page.getByLabel("Email").fill(`anat-${Date.now()}-${Math.round(Math.random() * 1e6)}@example.org`);
  await page.getByLabel("Password", { exact: true }).fill(password);
  await page.getByLabel("Confirm password").fill(password);
  await page.getByRole("checkbox").check();
  await signInSlot();
  await page.getByRole("button", { name: "Create account" }).click();
  await expect(page).toHaveURL(/\/dashboard$/);
});

test.afterEach(async () => {
  // Leave the shared page as the next test expects it.
  await page.unrouteAll({ behavior: "ignoreErrors" });
  await page.emulateMedia({ reducedMotion: null });
  await page.setViewportSize(DESKTOP);
});

test.afterAll(async () => {
  await context.close();
});

/** Collects failed responses, page errors and console errors (including three.js and React) until `stop()`. */
function watch(p: Page) {
  const problems: string[] = [];
  const onResponse = (r: import("@playwright/test").Response) => {
    if (r.status() >= 400 && !r.url().includes("/api/v1/auth/refresh")) problems.push(`${r.status()} ${r.request().method()} ${r.url()}`);
  };
  const onFailed = (r: Request) => {
    // Requests the browser cancels because the test navigates on (net::ERR_ABORTED) are not failures; real
    // failures show up as error statuses above or as other network errors here.
    if (r.failure()?.errorText !== "net::ERR_ABORTED") problems.push(`failed ${r.url()} ${r.failure()?.errorText}`);
  };
  const onPageError = (e: Error) => problems.push(`pageerror ${e.message}`);
  const onConsole = (m: import("@playwright/test").ConsoleMessage) => {
    if (IGNORED_CONSOLE.test(m.text())) return;
    if (m.type() === "error" || (m.type() === "warning" && /THREE|three|React/.test(m.text()))) problems.push(`console ${m.text().slice(0, 200)}`);
  };
  p.on("response", onResponse);
  p.on("requestfailed", onFailed);
  p.on("pageerror", onPageError);
  p.on("console", onConsole);
  return {
    problems,
    stop() {
      p.off("response", onResponse);
      p.off("requestfailed", onFailed);
      p.off("pageerror", onPageError);
      p.off("console", onConsole);
    },
  };
}

const distance = async () => Number(await page.locator("canvas").first().getAttribute("data-camera-distance"));
const status = () => page.locator("[data-model-status]").first();

test("all three organ models load from licensed files, with no failed requests or errors", async () => {
  test.setTimeout(180_000);
  const w = watch(page);
  const glb: Record<string, number> = {};
  const onResponse = (r: import("@playwright/test").Response) => {
    const m = /\/models\/(\w+\.glb)$/.exec(new URL(r.url()).pathname);
    if (m && r.request().method() === "GET") glb[m[1]] = r.status();
  };
  page.on("response", onResponse);
  for (const organ of ORGANS) {
    await page.goto(`/body/${organ}`);
    await page.getByRole("button", { name: "3D model" }).click();
    await expect(status()).toHaveAttribute("data-model-status", "ready", { timeout: 45_000 });
    await expect(page.getByText("3D anatomy is an educational visualization and does not represent a personalized medical scan.")).toBeVisible();
    await expect(page.getByText(/Simplified shape/)).toHaveCount(0);
    // Licence credit for the models is shown with them.
    await expect(page.getByRole("link", { name: "BodyParts3D" })).toBeVisible();
  }
  page.off("response", onResponse);
  w.stop();
  for (const organ of ORGANS) expect(glb[`${organ}.glb`], `${organ}.glb downloaded`).toBe(200);
  expect(w.problems).toEqual([]);
});

test("body explorer: diagram, real 3D body, organ selection, zoom, front/back, reset and list view", async () => {
  test.setTimeout(150_000);
  const w = watch(page);
  // Routing turns off the HTTP cache, so every model fetch below is a real request.
  await page.route("**/models/*.glb", (r) => r.continue());
  const modelRequests: string[] = [];
  const onRequest = (r: Request) => {
    if (/\/models\/\w+\.glb$/.test(r.url()) && r.method() === "GET") modelRequests.push(new URL(r.url()).pathname);
  };
  page.on("request", onRequest);
  await page.goto("/body");
  await expect(status()).toHaveAttribute("data-model-status", "ready", { timeout: 45_000 });
  // Diagram mode downloads no 3D models up front.
  expect(modelRequests).toEqual([]);

  await page.getByRole("button", { name: "3D view" }).click();
  await expect(status()).toHaveAttribute("data-model-status", "ready", { timeout: 45_000 });
  // Only the body is downloaded up front, not the detailed organs.
  expect(modelRequests).toEqual(["/models/body.glb"]);

  await expect.poll(distance).toBeGreaterThan(3);
  const home = await distance();
  await page.getByRole("button", { name: "Zoom in on the body" }).click();
  await expect.poll(distance).toBeLessThan(home * 0.9);

  // Select the heart by its hotspot: the detail panel follows, and only then is the detailed heart downloaded.
  await page.getByRole("button", { name: "Heart: show readings" }).click();
  await expect(page.getByRole("complementary", { name: "Selected body part" }).getByRole("heading", { name: "Heart" })).toBeVisible();
  await expect(status()).toHaveAttribute("data-model-status", "ready", { timeout: 45_000 });
  expect(modelRequests).toEqual(["/models/body.glb", "/models/heart.glb"]);
  await expect.poll(distance).toBeLessThan(1.5);

  // Reset returns the camera; choosing the heart again uses the already loaded model.
  await page.getByRole("button", { name: "Reset view" }).click();
  await expect(page.getByText("Nothing selected")).toBeVisible();
  await expect.poll(distance, { timeout: 10_000 }).toBeGreaterThan(home - 0.05);
  await page.getByRole("button", { name: "Heart: show readings" }).click();
  await expect(status()).toHaveAttribute("data-model-status", "ready");
  expect(modelRequests.filter((u) => u === "/models/heart.glb")).toHaveLength(1);

  // Back view: the side switch swings the camera round; hotspots stay reachable.
  await page.getByRole("button", { name: "Back", exact: true }).click();
  await expect(page.getByText("Nothing selected")).toBeVisible();
  await expect(page.getByRole("button", { name: "Lungs: show readings" })).toBeVisible();
  await page.getByRole("button", { name: "Lungs: show readings" }).click();
  await expect(page.getByRole("complementary", { name: "Selected body part" }).getByRole("heading", { name: "Lungs" })).toBeVisible();
  // Removed parts have no hotspot.
  for (const gone of ["Brain", "Liver", "Stomach", "Kidneys"]) await expect(page.getByRole("button", { name: `${gone}: show readings` })).toHaveCount(0);

  // Accessible alternative to the 3D view.
  await page.getByRole("button", { name: "List view" }).click();
  for (const name of PART_LABELS) await expect(page.getByRole("button", { name, exact: true })).toBeVisible();
  page.off("request", onRequest);
  w.stop();
  expect(w.problems).toEqual([]);
});

test("reduced motion: hotspots follow the camera jump to the back and never overlap", async () => {
  test.setTimeout(120_000);
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto("/body");
  await page.getByRole("button", { name: "3D view" }).click();
  await expect(status()).toHaveAttribute("data-model-status", "ready", { timeout: 45_000 });
  const centres = () =>
    page.evaluate(() =>
      [...document.querySelectorAll('button[aria-label$=": show readings"]')]
        .filter((b) => getComputedStyle(b).visibility === "visible")
        .map((b) => {
          const r = b.getBoundingClientRect();
          return { name: b.getAttribute("aria-label")!.split(":")[0], x: r.x + r.width / 2, y: r.y + r.height / 2 };
        }),
    );
  const apart = (pts: { name: string; x: number; y: number }[], label: string) => {
    for (let i = 0; i < pts.length; i++)
      for (let j = i + 1; j < pts.length; j++)
        expect(Math.hypot(pts[i].x - pts[j].x, pts[i].y - pts[j].y), `${pts[i].name} / ${pts[j].name} (${label})`).toBeGreaterThanOrEqual(24);
  };
  for (const side of ["Front", "Back"]) {
    await page.getByRole("button", { name: side, exact: true }).click();
    // All four buttons, visible after the one-step camera move, none overlapping (WCAG 2.5.8 target size).
    await expect.poll(async () => (await centres()).length, { message: `visible hotspots, ${side}` }).toBe(ORGANS.length);
    apart(await centres(), side);
  }
  // From the back the lungs' hotspot (on the patient's right lung) appears to the right of the heart (patient's left).
  const back = await centres();
  expect(back.find((p) => p.name === "Lungs")!.x).toBeGreaterThan(back.find((p) => p.name === "Heart")!.x);

  // On a phone the organs crowd together: the buttons that are shown never overlap, and every part stays
  // reachable through the part buttons beside the view.
  await page.setViewportSize({ width: 390, height: 844 });
  await page.getByRole("button", { name: "Front", exact: true }).click();
  // With three parts, heart and lungs sit close enough on a phone that one of their buttons may be hidden (it was
  // "> 2 of 4" before the brain was removed; "> 2 of 3" would forbid the designed collision handling).
  await expect.poll(async () => (await centres()).length).toBeGreaterThanOrEqual(2);
  apart(await centres(), "phone");
  const panel = page.getByRole("complementary", { name: "Selected body part" });
  for (const name of PART_LABELS) await expect(panel.getByRole("button", { name, exact: true })).toBeVisible();
});

test("dashboard stage: the organ switcher loads each organ; keyboard and controls work", async () => {
  test.setTimeout(150_000);
  const w = watch(page);
  await page.goto("/dashboard");
  const stage = page.getByRole("region", { name: "Body part viewer" });
  await expect(stage.locator("[data-model-status]")).toHaveAttribute("data-model-status", "ready", { timeout: 45_000 });
  for (const name of ["Heart", "Lungs", "Legs", "Body"]) {
    await stage.getByRole("button", { name, exact: true }).click();
    await expect(stage.locator("[data-model-status]")).toHaveAttribute("data-model-status", "ready", { timeout: 45_000 });
  }
  await stage.getByRole("button", { name: "Heart", exact: true }).click();
  await stage.getByRole("button", { name: "3D", exact: true }).click();
  await expect(stage.locator("[data-model-status]")).toHaveAttribute("data-model-status", "ready", { timeout: 45_000 });
  // The stage keeps one canvas while switching organs (no new WebGL context per organ).
  await expect(stage.locator("canvas")).toHaveCount(1);
  // Keyboard: the switcher and the view controls are reachable and named.
  await stage.getByRole("button", { name: "Lungs", exact: true }).focus();
  await page.keyboard.press("Enter");
  await expect(page.getByRole("heading", { name: "Blood oxygen trends" })).toBeVisible();
  await expect(stage.getByRole("toolbar", { name: "3D view controls" }).getByRole("button")).toHaveCount(5);
  w.stop();
  expect(w.problems).toEqual([]);
});

test("a missing model file shows the labelled simplified shape", async () => {
  await page.route("**/models/heart.glb", (r) => r.fulfill({ status: 404, body: "" }));
  await page.goto("/body/heart");
  await page.getByRole("button", { name: "3D model" }).click();
  await expect(status()).toHaveAttribute("data-model-status", "missing", { timeout: 30_000 });
  await expect(page.getByText(/Simplified shape: .*public\/models\/heart\.glb.* is missing\./)).toBeVisible();
});

test("a model that fails to load shows an error and can be retried", async () => {
  // HEAD succeeds (the file "exists"), but its content is not a GLB: the loader fails.
  await page.route("**/models/lungs.glb", (r) => r.fulfill({ status: 200, contentType: "model/gltf-binary", body: "not a model" }));
  await page.goto("/body/lungs");
  await page.getByRole("button", { name: "3D model" }).click();
  await expect(status()).toHaveAttribute("data-model-status", "error", { timeout: 30_000 });
  await expect(page.getByRole("alert").filter({ hasText: "The 3D model of the lungs could not be loaded" })).toBeVisible();
  await page.unroute("**/models/lungs.glb");
  await page.getByRole("button", { name: "Try again" }).click();
  await expect(status()).toHaveAttribute("data-model-status", "ready", { timeout: 45_000 });
});

test("responsive: no horizontal overflow, controls and cards inside the viewport", async () => {
  test.setTimeout(240_000);
  for (const [width, height] of [[1440, 900], [1024, 768], [768, 1024], [390, 844]] as const) {
    await page.setViewportSize({ width, height });
    // Every full page load restores the session through /auth/refresh (60 a minute per address), so the other part
    // pages, which share the legs page's layout, are only checked at phone width, where the halo ring overflowed.
    const parts = width < 768 ? ORGANS.map((o) => `/body/${o}`) : ["/body/legs"];
    for (const path of ["/dashboard", "/body", ...parts]) {
      await page.goto(path);
      await expect(status()).toHaveAttribute("data-model-status", /ready|missing/, { timeout: 45_000 });
      const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
      expect(overflow, `overflow at ${width}px on ${path}`).toBeLessThanOrEqual(1);
      for (const el of await page.getByRole("toolbar", { name: "3D view controls" }).all()) {
        const b = await el.boundingBox();
        expect(b && b.x >= 0 && b.x + b.width <= width, `toolbar inside ${width}px on ${path}`).toBeTruthy();
      }
    }
    // Dashboard stage cards stay inside the window.
    await page.goto("/dashboard");
    const stage = page.getByRole("region", { name: "Body part viewer" });
    await expect(stage.locator("[data-model-status]")).toHaveAttribute("data-model-status", "ready", { timeout: 45_000 });
    for (const card of await stage.locator(".glass").all()) {
      const b = await card.boundingBox();
      if (b) expect(b.x >= -1 && b.x + b.width <= width + 1, `card inside ${width}px`).toBeTruthy();
    }
  }
});

test("accessibility: no WCAG A/AA violations on the 3D pages (axe-core)", async () => {
  test.setTimeout(150_000);
  // axe-core is already installed (through eslint-plugin-jsx-a11y); nothing extra is added.
  const axeSource = readFileSync(require.resolve("axe-core/axe.min.js"), "utf8");
  // Measure the settled page. Without this, axe can sample a card while it fades in (framer-motion opacity),
  // which reported 2.6–2.8:1 for a label whose final contrast is above 5:1. The app skips entrance
  // animations under reduced motion, so the page is in its final state as soon as it renders.
  await page.emulateMedia({ reducedMotion: "reduce" });
  const run = async (tags: string[]) => {
    await page.addScriptTag({ content: axeSource });
    return page.evaluate(async (t) => {
      // @ts-expect-error axe is injected above
      const r = await window.axe.run(document, { runOnly: { type: "tag", values: t } });
      // Rule, element and axe's explanation, so a failure says exactly what to fix.
      return r.violations.flatMap((v: { id: string; nodes: { target: string[]; failureSummary?: string }[] }) =>
        v.nodes.map((n) => `${v.id}: ${n.target.join(" ")} — ${(n.failureSummary ?? "").replace(/\s+/g, " ").slice(0, 240)}`),
      );
    }, tags);
  };
  const AA = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"];
  for (const path of ["/dashboard", "/body", "/body/heart", "/body/lungs"]) {
    await page.goto(path);
    await expect(status()).toHaveAttribute("data-model-status", /ready|missing/, { timeout: 45_000 });
    expect(await run(AA), `axe on ${path}`).toEqual([]);
  }
  // The list view, the non-3D way to every part's information.
  await page.goto("/body");
  await page.getByRole("button", { name: "List view" }).click();
  expect(await run(AA), "axe on the list view").toEqual([]);
});

test("no duplicate API requests on the body explorer and the dashboard", async () => {
  for (const path of ["/body", "/dashboard"]) {
    let gets: string[] = [];
    const onRequest = (r: Request) => {
      if (r.method() === "GET" && r.url().includes("/api/v1/") && !r.url().includes("/stream")) gets.push(r.url());
    };
    // Count only this page's requests: the previous page may still be loading, and its requests (often the
    // same overview) must not be counted as duplicates of this page's.
    const reset = (f: Frame) => {
      if (f === page.mainFrame() && new URL(f.url()).pathname === path) gets = [];
    };
    page.on("request", onRequest);
    page.on("framenavigated", reset);
    await page.goto(path);
    await expect(status()).toHaveAttribute("data-model-status", "ready", { timeout: 45_000 });
    await page.waitForTimeout(1500);
    page.off("request", onRequest);
    page.off("framenavigated", reset);
    const dup = gets.filter((u, i) => gets.indexOf(u) !== i);
    expect(dup, `duplicate GETs on ${path}`).toEqual([]);
  }
});
