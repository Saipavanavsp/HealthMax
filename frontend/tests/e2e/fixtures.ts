import { test as base, type BrowserContext } from "@playwright/test";
import { refreshSlot } from "./sign-in-budget";

export { expect } from "@playwright/test";
export type { Browser, BrowserContext, Frame, Locator, Page, Request, Response } from "@playwright/test";

/*
 * Every spec imports `test` from here, so that every browser context paces its session refreshes through the shared
 * budget (sign-in-budget.ts): a full page load restores the session with POST /api/v1/auth/refresh, and the suite
 * made more than the 60 a minute per address the backend allows once all anatomy tests ran (CI 2026-12-28).
 * Contexts come from the built-in `context` fixture and from `browser.newContext()` in specs, so both are covered.
 */
const paced = new WeakSet<BrowserContext>();

async function pace(context: BrowserContext): Promise<void> {
  if (paced.has(context)) return;
  paced.add(context);
  await context.route("**/api/v1/auth/refresh", async (route) => {
    await refreshSlot();
    await route.continue();
  });
}

export const test = base.extend<object, { paceNewContexts: void }>({
  paceNewContexts: [
    async ({ browser }, provide) => {
      const newContext = browser.newContext.bind(browser);
      browser.newContext = async (...args: Parameters<typeof newContext>) => {
        const context = await newContext(...args);
        await pace(context);
        return context;
      };
      await provide();
      browser.newContext = newContext;
    },
    { scope: "worker", auto: true },
  ],
  // The fixture callback is named `provide`, not `use`, so the React hooks lint rule does not mistake it for a hook.
  context: async ({ context }, provide) => {
    await pace(context);
    await provide(context);
  },
});
