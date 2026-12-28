import { readFileSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { test } from "@playwright/test";

/*
 * The backend allows 10 sign-in requests per client IP in ANY 60-second interval (sliding window, PR1-05; signing up
 * also signs in). The whole suite runs from one address, so on a fast runner it could exceed that budget - the old
 * fixed-window limiter hid this by resetting at minute boundaries. The limit is not relaxed for tests: instead every
 * sign-up or sign-in waits here for a free slot, as a real client honouring Retry-After would, and the current test's
 * timeout is extended by the time spent waiting.
 *
 * The timestamps are kept in a file, not in module state: after a failed test Playwright replaces the worker process,
 * which would reset an in-memory list while the server still counts the earlier sign-ins (CI 2026-12-28: a failing
 * spec's retry plus the next two spec files got "Too many requests"). Tests run in one worker at a time
 * (E2E_WORKERS=1), so plain read/write is enough; stale entries from an earlier run expire like any others.
 */
const LIMIT = 10;
const WINDOW_MS = 61_000; // one second of margin over the server's 60 s window
const FILE = join(tmpdir(), "healthmax-e2e-sign-in-stamps.json");

function load(): number[] {
  try {
    const data: unknown = JSON.parse(readFileSync(FILE, "utf8"));
    return Array.isArray(data) ? data.filter((n): n is number => typeof n === "number") : [];
  } catch {
    return [];
  }
}

export async function signInSlot(): Promise<void> {
  for (;;) {
    const now = Date.now();
    const stamps = load()
      .filter((t) => now - t < WINDOW_MS)
      .sort((a, b) => a - b);
    if (stamps.length < LIMIT) {
      stamps.push(now);
      writeFileSync(FILE, JSON.stringify(stamps));
      return;
    }
    const waitMs = WINDOW_MS - (now - stamps[0]) + 250;
    const info = test.info();
    info.setTimeout(info.timeout + waitMs);
    await new Promise((resolve) => setTimeout(resolve, waitMs));
  }
}
