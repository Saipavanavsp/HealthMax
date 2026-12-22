# Phase 8 visual regression

Screenshot comparisons for the main screens, added in Phase 8. They complement the functional Playwright
suite: the functional tests check behaviour with real data, these check that the layout and styling of the
key screens do not change by accident.

## Running

The stack must be running (Docker backend plus a frontend on the URL given).

```bash
cd frontend
E2E_BASE_URL=http://localhost:3000 npm run test:visual                      # compare
E2E_BASE_URL=http://localhost:3000 npm run test:visual -- --update-snapshots # accept an intended change
```

On Windows PowerShell set the variable first: `$env:E2E_BASE_URL = "http://localhost:3000"`.

- Config: `frontend/playwright.visual.config.ts` (inherits `playwright.config.ts`).
- Spec: `frontend/tests/e2e/visual.spec.ts`.
- Baselines: `frontend/tests/e2e/__screenshots__/<platform>/`. Only `win32` baselines exist so far.
- The main e2e suite (`npm run test:e2e`, and CI) ignores `visual.spec.ts`, so CI is not affected.

## What is covered (18 screenshots, 6 tests)

| Test | Screens |
| --- | --- |
| signed out (1440 × 900) | login, register |
| patient, desktop (1440 × 900) | dashboard, monitoring, body explorer, organ page (liver), assistant, documents, reports, notifications, settings |
| dark theme | dashboard, monitoring |
| pinned sidebar | the navigation, pinned open with labels (element screenshot) |
| patient, phone (390 × 844, touch) | dashboard, assistant, monitoring, open navigation drawer |

## How the screenshots are made stable

Each run registers a new patient with no readings, so the screens show the same empty states and welcome
content every time. Before each comparison:

- **Text that changes between runs is replaced with fixed text**: dates and times (`<time>` elements, the
  session line in Settings, "Data last loaded …"), the greeting (it depends on the hour), the generated
  e-mail address, and the "Taken at" field, which defaults to the current time. Masking was tried first and
  did not work: "3:29 PM" and "10:43 AM" have different widths, so the masks themselves differed.
- **The 3D canvas is masked**: WebGL output depends on the GPU and driver.
- **The development-server overlay badge is hidden**, so the same baselines match `next dev` and the
  production build.
- Reduced motion is on and animations are disabled.

Tolerance: per-pixel colour threshold `0.05` and at most **150 differing pixels** per screenshot. A ratio
(1 % of the image) was tried first and was too loose: on the long dashboard screenshot a recoloured primary
button is about 0.1 % of the image and passed.

## Results (2026-11-17, Windows 11, Chromium, production build and dev server)

| Check | Result |
| --- | --- |
| Baselines recorded on the production build | 6 / 6 tests |
| Repeat on the production build, three times, more than a minute after recording, new account each time | 18 / 18 passed |
| Same baselines against the development server | 6 / 6 passed |
| Pinned-sidebar test repeated 8 times | 8 / 8 passed |

### Self-check: does the suite catch regressions?

A deliberate change is injected with `VISUAL_SELF_CHECK_CSS` (a style sheet added to every page before the
screenshot); the suite must fail. Run against the final baselines on the production build:

| Injected change | Tests that failed (of 6) |
| --- | --- |
| Primary buttons turned red (`--brand`) | 5 |
| Submit buttons hidden | 5 |
| Secondary text ~10 % lighter (`--muted`) | 5 |
| Card radius 24 px → 32 px | 3 |
| Page background tint `#f0f2f5` → `#f2eeea` | 1 |

Every injected change was caught by at least one test. A very subtle background tint is caught by only one
test (most of that area is covered by cards and the colour difference is close to the per-pixel threshold).

## Known limits

- **Empty-state screens only.** Screens filled with readings, charts and AI answers are covered by the
  functional e2e tests, not by screenshots, because the data and dates differ on every run.
- **Windows baselines only.** Font rendering differs between operating systems, so Linux (CI) baselines must
  be recorded on Linux with `--update-snapshots` before the suite can run in CI.
- **Dashboard reflow after pinning the sidebar.** When the sidebar is pinned on the dashboard, the trend panel
  next to it settled a few pixels differently in about half of the runs. The pinned-sidebar test therefore
  screenshots only the navigation. The cause (a layout settling race in the trend panel after the width
  change) was not investigated further.
- The 3D view itself is not compared (masked); its behaviour is checked by the functional suite and by the
  performance probe in `phase8-implementation-report.md`.
