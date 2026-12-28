import { readFileSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { test } from "@playwright/test";

/*
 * The backend limits auth requests per client IP in ANY 60-second interval (sliding window, PR1-05): 10 sign-ins
 * (signing up also signs in) and 60 session refreshes (every full page load restores the session with one). The
 * whole suite runs from one address, so on a fast runner it could exceed those budgets. The limits are not relaxed
 * for tests: instead every sign-up, sign-in and refresh waits here for a free slot, as a real client honouring
 * Retry-After would, and the current test's timeout is extended by the time spent waiting.
 *
 * The timestamps are kept in files, not in module state: after a failed test Playwright replaces the worker process,
 * which would reset an in-memory list while the server still counts the earlier requests (CI 2026-12-28: a failing
 * spec's retry plus the next two spec files got "Too many requests"). Tests run in one worker at a time
 * (E2E_WORKERS=1), so plain read/write is enough; stale entries from an earlier run expire like any others.
 */
const WINDOW_MS = 61_000; // one second of margin over the server's 60 s window

function load(file: string): number[] {
  try {
    const data: unknown = JSON.parse(readFileSync(file, "utf8"));
    return Array.isArray(data) ? data.filter((n): n is number => typeof n === "number") : [];
  } catch {
    return [];
  }
}

async function slot(name: string, limit: number): Promise<void> {
  const file = join(tmpdir(), `healthmax-e2e-${name}-stamps.json`);
  for (;;) {
    const now = Date.now();
    const stamps = load(file)
      .filter((t) => now - t < WINDOW_MS)
      .sort((a, b) => a - b);
    if (stamps.length < limit) {
      stamps.push(now);
      writeFileSync(file, JSON.stringify(stamps));
      return;
    }
    const waitMs = WINDOW_MS - (now - stamps[0]) + 250;
    try {
      const info = test.info();
      info.setTimeout(info.timeout + waitMs);
    } catch {
      // Outside a test (a hook's route handler firing late): just wait.
    }
    await new Promise((resolve) => setTimeout(resolve, waitMs));
  }
}

/** Wait for a free sign-in slot (10 a minute per address). Call right before submitting sign-up or sign-in. */
export const signInSlot = () => slot("sign-in", 10);

/** Wait for a free refresh slot (server allows 60 a minute; 55 leaves room for the app's own retries). */
export const refreshSlot = () => slot("refresh", 55);
