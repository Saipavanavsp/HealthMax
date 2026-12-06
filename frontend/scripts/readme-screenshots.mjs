// Takes the screenshots in docs/screenshots/ for the README, against a running local stack.
//
//   docker compose up -d backend        (API on :8000)
//   cd frontend && npm run dev          (web on :3000)
//   node scripts/readme-screenshots.mjs
//
// It registers a fresh demo patient, fills 60 days of simulated device readings (POST /health/simulate),
// runs the anomaly analysis, then signs in through the real login form and captures each main screen.
import { mkdir } from "node:fs/promises";
import { fileURLToPath } from "node:url";
import { chromium } from "@playwright/test";

const WEB = process.env.WEB_URL ?? "http://localhost:3000";
const API = process.env.API_URL ?? "http://localhost:8000/api/v1";
const OUT = new URL("../../docs/screenshots/", import.meta.url);
const email = `demo-${Date.now()}@example.org`;
const password = "Correct-Horse-42";

async function api(path, body, token, method = body === undefined ? "GET" : "POST") {
  const res = await fetch(`${API}${path}`, {
    method,
    headers: { "Content-Type": "application/json", ...(token ? { Authorization: `Bearer ${token}` } : {}) },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (!res.ok) throw new Error(`${path}: ${res.status} ${await res.text()}`);
  return res.json();
}

await api("/auth/register", { email, password, full_name: "Alex Morgan" });
const { access_token: token } = await api("/auth/login", { email, password });
await api("/health/simulate", { days: 60, seed: 42 }, token);
// The machine-learning features only run with the patient's consent (Settings > "Let AI features analyse my data").
await api("/users/me", { patient_profile: { consent_ai_processing: true } }, token, "PATCH");
await api("/anomaly/analyze", {}, token).catch((e) => console.warn("anomaly analysis skipped:", e.message));

// Run the bundled demo recordings through the activity and fall models, as the pages' own "Demo recording" buttons do.
const recordedAt = new Date().toISOString();
for (const [kind, id] of [["activity", "uci-har-test-subject-2"], ["fall-detection", "synthetic-fall_forward"]]) {
  const s = await api(`/${kind}/samples/${id}`, undefined, token);
  const body = { recorded_at: recordedAt, sample_rate_hz: s.sample_rate_hz, acc_unit: s.acc_unit, acc: s.acc, gyro: s.gyro,
    source: s.synthetic ? "simulated" : "public_dataset" };
  await api(`/${kind}/predict`, body, token).catch((e) => console.warn(`${kind} skipped:`, e.message));
}

await mkdir(OUT, { recursive: true });
const browser = await chromium.launch();
const page = await browser.newPage({ viewport: { width: 1440, height: 900 }, colorScheme: "light", reducedMotion: "reduce" });

async function shot(name, opts = {}) {
  // Not "networkidle": the live event stream keeps the network busy. Give charts, lazy chunks and the 3D scene time.
  await page.waitForTimeout(4000);
  await page.addStyleTag({ content: "nextjs-portal{display:none !important}" }); // dev-server badge
  await page.screenshot({ path: fileURLToPath(new URL(`${name}.png`, OUT)), fullPage: opts.fullPage ?? false });
  console.log("saved", name);
}

await page.goto(`${WEB}/login`);
await shot("login");
await page.getByLabel("Email").fill(email);
await page.getByLabel("Password").fill(password);
await page.getByRole("button", { name: "Sign in" }).click();
await page.waitForURL(/\/dashboard$/);

for (const [path, name] of [
  ["/dashboard", "dashboard"],
  ["/monitoring", "monitoring"],
  ["/body", "body-explorer"],
  ["/anomalies", "anomalies"],
  ["/activity", "activity"],
  ["/fall-detection", "fall-detection"],
  ["/notifications", "notifications"],
]) {
  await page.goto(`${WEB}${path}`);
  await page.locator("main h1").first().waitFor();
  await shot(name, { fullPage: name === "activity" }); // its results sit below the model card
}

// AI assistant: a report request, so the data agents gather the readings, the local LLM (Ollama) writes the summary
// and reviews it for safety. The first request also loads the model into memory, so allow a few minutes.
await page.goto(`${WEB}/assistant`);
await page.getByLabel("Your request").fill("Generate my weekly report");
await page.getByRole("button", { name: "Send" }).click();
await page.waitForURL(/conversation=/);
await page.getByText("Completed").first().waitFor({ timeout: 360_000 });
// The composer sticks to the bottom of the viewport; in a full-page capture it would cover the answer.
await page.getByRole("form", { name: "Ask the agents" }).evaluate((form) => {
  for (let el = form; el && el !== document.body; el = el.parentElement) {
    if (["sticky", "fixed"].includes(getComputedStyle(el).position)) el.style.position = "static";
  }
});
await shot("assistant", { fullPage: true });

await page.getByRole("link", { name: "Open the execution trace" }).first().click();
await page.getByRole("heading", { name: "Execution trace" }).first().waitFor();
await shot("assistant-trace", { fullPage: true });

await browser.close();
console.log("demo account:", email);
