import { test } from "@playwright/test";

/*
 * The backend allows 10 sign-in requests per client IP in ANY 60-second interval (sliding window, PR1-05; signing up
 * also signs in). The whole suite runs from one address, so on a fast runner it could exceed that budget - the old
 * fixed-window limiter hid this by resetting at minute boundaries. The limit is not relaxed for tests: instead every
 * sign-up or sign-in waits here for a free slot, as a real client honouring Retry-After would, and the current test's
 * timeout is extended by the time spent waiting. Tests run in one worker (E2E_WORKERS=1), so this module's state is
 * shared by every spec file.
 */
const LIMIT = 10;
const WINDOW_MS = 61_000; // one second of margin over the server's 60 s window
const stamps: number[] = [];

export async function signInSlot(): Promise<void> {
  for (;;) {
    const now = Date.now();
    while (stamps.length && now - stamps[0] >= WINDOW_MS) stamps.shift();
    if (stamps.length < LIMIT) {
      stamps.push(now);
      return;
    }
    const waitMs = WINDOW_MS - (now - stamps[0]) + 250;
    const info = test.info();
    info.setTimeout(info.timeout + waitMs);
    await new Promise((resolve) => setTimeout(resolve, waitMs));
  }
}
