# Phase 8 implementation report: UI/UX redesign

Date: 2026-11-17. Scope: the Next.js frontend only. No backend code, API, schema, authorization, consent,
safety, approval or audit behaviour was changed. Everything shown uses the existing endpoints and
simulated demonstration data.

Related documents: [phase8-ui-audit.md](phase8-ui-audit.md) (starting point),
[phase8-design-system.md](phase8-design-system.md) (tokens and components),
[phase8-visual-regression.md](phase8-visual-regression.md) (screenshot tests).
Screenshots: [phase8-screenshots/](phase8-screenshots/).

## Summary by stage

| Stage | What changed |
| --- | --- |
| 1. Audit and design system | Audit of all 27 routes. Semantic tokens added (elevated surface, burgundy, slate, five chart series) for light and dark. Type roles (`type-display`, `type-title`, `type-section`, `type-label`, `type-metric`), surfaces (`card`, `glass`) and press feedback (`pressable`). Outfit replaces Playfair Display as the display face. Legacy radius and shadow classes normalised in 29 files. New shared `Segmented` control replaces four hand-made ones. |
| 2. Application shell | Sidebar: compact icon rail with tooltips, or pinned open with section labels (remembered per browser); red active-page marker; frosted surface. Theme switch moved into the top bar. Phone drawer unchanged in behaviour. The nav label is now "Body explorer". |
| 3. Dashboard | Large glass organ stage with floating value cards and a part switcher; "Medical Dashboard" title beside the profile facts HealthMax holds; trends follow the chosen organ; daily vital-signs table. Measured values (latest measurements) come before the separately labelled AI-insights panel. Recent activity now also lists assistant workflows and uploaded documents. |
| 4. Monitoring | Shared range control; a provenance legend (measured, entered, simulated, model estimate; thresholds are reminders, not alarms). |
| 5. Body explorer and organs | `/body` now hosts the interactive 3D body (front and back views, list alternative) above the organ index. Organ pages: glass organ with halo, display title, and a new "About these readings" panel with general information and per-measurement data availability and source. Both 3D scenes render on demand only. |
| 6. Assistant | Conversational layout: welcome with suggested questions, user bubbles, assistant avatar beside each workflow card (live steps, approvals, results and safety checks unchanged), "Starting the workflow" state, retry after a failed send, safety note under the composer. |
| 7. Documents and reports | Reports: an explanatory empty state. Documents: deletion confirmation toast. (Drag-and-drop upload with progress already existed.) |
| 8. Care and notifications | Care cards show readings, unread alerts and consent as small stat tiles; pill quick links. Notifications use the shared toggle and a toast after "Mark all read". New `Toast` provider. |
| 9. Responsive and accessibility | 21 routes checked at all eight required viewports; one overflow fixed. axe-core WCAG 2.x AA scan of 23 pages in both themes: 6 rule violations fixed, none remaining. Keyboard checks. |
| 10. Performance and visual regression | Production build measured (below). Visual regression suite with 18 screenshots, verified for stability and for catching regressions. |
| 11. Regression | All checks below. |

## Test and build results (actual output, 2026-11-17)

| Check | Command | Result |
| --- | --- | --- |
| TypeScript | `npx tsc --noEmit` | pass, 0 errors |
| ESLint | `npx eslint .` | pass, 0 problems |
| Unit tests | `npx vitest run` | 54 / 54 passed (9 files) |
| Production build | `npm run build` | pass, 30 routes, 28 s |
| End-to-end, against the production build and the Docker backend | `npx playwright test` | 8 / 8 passed (2.1 min), including the LLM-backed agent workflow |
| Visual regression | `npm run test:visual` | 6 / 6; 18 / 18 over three repeats; see the visual-regression document |
| Backend (PostgreSQL in Docker) | `docker compose --profile test run --rm backend-test pytest -q` | 272 / 272 passed (no backend files changed) |
| Accessibility (axe-core, WCAG 2.x A/AA) | scripted scan, 23 pages × 2 themes, production build | 0 violations |

Baseline before Phase 8 work began: 7 / 8 e2e passed. The failure (`auth-flow`: the page heading no longer
contained the user's name after the dashboard title change) was fixed in Stage 1 by making the personal
greeting the page heading.

One unit test was updated, not weakened: `ConfusionMatrix` asserted the exact shading percentage
(share × 50 %). The scale is now share × 42 % so dark-theme cell labels keep 4.5:1 contrast; the test
asserts the new values (34 % and 8 %) and still checks that shading follows the share.

## Accessibility findings

Tool: axe-core 4.14 (already installed through `eslint-plugin-jsx-a11y`; nothing added), rules tagged
WCAG 2.0, 2.1 and 2.2 A/AA, on 23 pages × light and dark.

| Rule | Where | Fix |
| --- | --- | --- |
| `label-content-name-mismatch` (serious) | Account menu, every page | Accessible name built from the visible text with a hidden "Account menu:" prefix |
| `label-content-name-mismatch` | "Mark read" buttons | Visible text first, notification title as hidden suffix |
| `nested-interactive` (serious) | 3D body explorer | Wrapper is a labelled group; only the canvas has the image role, so the part buttons stay reachable |
| `definition-list` (serious) | Dashboard trend summary | Badge moved out of the `<dl>` |
| `color-contrast` (serious) | Danger button, dark theme (2.75:1) | Dark label on the light-red button |
| `color-contrast` | Confusion matrix cells, dark theme (4.32:1) | Shading capped so cells never reach mid-grey |

After the fixes: **0 violations** on all 46 page/theme combinations.

Keyboard and motion checks (scripted, 1440 × 900 and 390 × 844):

- 89 tab stops on the dashboard; all show a visible focus indicator; skip link, navigation, search, primary
  actions, the organ switcher, range controls and panel actions are reachable.
- The organ switcher changes the stage and trends from the keyboard.
- Account menu opens with Enter, closes with Escape and returns focus to its trigger.
- Phone drawer opens and closes from the keyboard.
- With `prefers-reduced-motion`, transitions are 0 ms; card entrances and camera moves are skipped.
- Status is never colour-only: every badge, zone and severity carries a word or a labelled icon.

Not checked with real assistive technology (screen readers, switch access); only automated rules and
scripted keyboard paths.

## Responsive findings

21 patient routes at 1920 × 1080, 1440 × 900, 1366 × 768, 1024 × 768, 768 × 1024, 430 × 932, 390 × 844 and
375 × 812 (168 page views): no horizontal overflow after one fix (the per-class metrics table on
Model performance now scrolls inside its card), no console errors. Layout fixes found by looking at the
screenshots: AI insights panel too narrow at 1024 px (now full width below 1280 px); assistant composer too
tall on phones (safety note moved below it). On phones the dashboard shows the title first, then the organ
with its three value cards in a row, then the panels.

## Performance findings

Measured on the production build (`next start`), Chromium with the real GPU (RTX 5050, Direct3D 11), signed
in as a patient with 30 days of simulated data.

| Route | JS transferred on first visit | API requests | Duplicate API GETs | LCP | Long tasks | WebGL draw calls in 3 s idle |
| --- | --- | --- | --- | --- | --- | --- |
| /dashboard | 686 kB (cold cache) | 19 | none | 588 ms | 5 (734 ms) | 0 |
| /body | cached | 6 | none | 152 ms | 2 (357 ms) | 0 |
| /body/heart | cached | 15 | none | 104 ms | 0 | 0 |
| /monitoring | cached | 9 | none | 108 ms | 0 | — |
| /assistant, /documents, /reports, /notifications | cached | 4–5 | none | 68–72 ms | 0 | — |

- **3D code is loaded only where it is used.** The three.js / post-processing chunk (1.15 MB raw) is
  downloaded by `/dashboard` and `/body` only; with a cleared cache, monitoring, assistant, reports,
  documents and settings do not request it.
- **No rendering while idle.** Both 3D scenes switched from continuous rendering to on-demand rendering;
  the camera, glow easing and controls request frames only while something moves. Measured: 0 draw calls in
  3 s of idle on every 3D page.
- **One canvas per page.** The dashboard previously mounted two WebGL scenes (organ stage and full body
  explorer); the body explorer moved to `/body`.
- **No duplicate requests.** TanStack Query keys are shared, so panels that need the same overview or trend
  reuse one request.
- Pixel ratio is capped (1–1.75 on capable GPUs, 1 in light mode); phones and CPU-only WebGL get the light
  scene without bloom or transmission; no WebGL shows a flat illustration.
- Remaining cost: 5 long tasks (734 ms total) on the dashboard's first load, mostly three.js start-up and
  shader compilation. LCP is unaffected (the title paints first), but the main thread is busy for that time.

## Data honesty and safety (unchanged rules, re-checked)

- Every value on the redesigned screens comes from existing endpoints; nothing is hard-coded.
- Simulated values say "Simulated demo data" in words; sources are shown on cards, tables and organ pages.
- Liver, stomach and kidneys show "No data available yet"; organ pages show general information only and no
  scores or inferences.
- AI insights are a separate, labelled "Model output" panel; fall-like events remain "fall-like" and
  "unconfirmed".
- The assistant still shows every workflow step, the approval card and the safety checks; the frontend
  sends the same requests as before, so backend authorization, consent and approval are unchanged.
- "Informational only. Not a medical diagnosis." appears on the dashboard, body explorer and organ pages.

## Files

New:

- `frontend/components/body-explorer/organ-stage.tsx` (dashboard organ stage)
- `frontend/components/dashboard/vitals-overview.tsx` (title, trends, vital-signs table)
- `frontend/components/ui/segmented.tsx`, `frontend/components/ui/toast.tsx`
- `frontend/playwright.visual.config.ts`, `frontend/tests/e2e/visual.spec.ts`,
  `frontend/tests/e2e/__screenshots__/win32/*.png` (18 baselines)
- `docs/phase8-ui-audit.md`, `docs/phase8-design-system.md`, `docs/phase8-implementation-report.md`,
  `docs/phase8-visual-regression.md`, `docs/phase8-screenshots/*.png` (13)

Removed: `frontend/components/dashboard/health-trends.tsx` (replaced by `vitals-overview.tsx`).

Modified (53 files in total with the above): global styles and fonts (`app/globals.css`, `app/layout.tsx`,
`app/page.tsx`, `app/(auth)/layout.tsx`, `app/(app)/body/page.tsx`); the shell (`app-shell.tsx`,
`page-header.tsx`); primitives (`ui/button.tsx`, `ui/panel.tsx`, `providers/app-providers.tsx`); dashboard
(`dashboard-view.tsx`, `measurements-panel.tsx`, `today-panel.tsx`, `health/metric-card.tsx`); body explorer
(`body-explorer.tsx`, `body-scene.tsx`, `organ-scene.tsx`, `organ-dashboard.tsx`, `detail-panel.tsx`,
`parts.ts`, `gpu.ts`); monitoring (`monitoring-view.tsx`, `trend-panel.tsx`, `csv-import-panel.tsx`);
assistant and reports (`assistant-view.tsx`, `reports-view.tsx`, `result-view.tsx`, `approval-panel.tsx`,
`dashboard-view.tsx`, `performance-view.tsx`); documents (`documents-view.tsx`, `document-viewer.tsx`,
`knowledge-view.tsx`, `search-view.tsx`); care and notifications (`care-view.tsx`,
`notifications-view.tsx`); ML pages (`model-metrics.tsx` and the radius normalisation in the other
`ml/*` views); `admin/*`, `auth/register-form.tsx`, `settings/profile-form.tsx`, `charts/trend-chart.tsx`,
`anatomy/anatomy-figure.tsx` (radius normalisation); `package.json` (`test:visual` script, no new packages);
`playwright.config.ts` (ignores the visual spec); `tests/unit/ml.test.tsx` (see above).

No packages were installed or upgraded.

## Remaining limitations

- **3D models are placeholders.** No `.glb` files are in `frontend/public/models/`; the organs are simple
  original shapes. Licensed models (`heart.glb`, `brain.glb`, `lungs.glb`, `liver.glb`, `stomach.glb`,
  `kidneys.glb`, `legs.glb`, `body.glb`) replace them automatically.
- **Back view** turns the camera to the back of the same figure; there are no separate back-of-body regions.
- **Care centre and professional dashboard** were restyled but not re-photographed: the screenshot account is
  a patient. Their behaviour is covered by the e2e suite (`phase6`, `regression` specs).
- **Visual regression** covers empty-state screens and has Windows baselines only (see its document).
- **Accessibility** was checked with automated rules and scripted keyboard paths, not with screen readers or
  by people with disabilities.
- **Dashboard first load** spends about 0.7 s in long tasks starting the 3D scene.
- **Docker frontend image** (port 3000) still contains the pre-Phase 8 build until it is rebuilt with
  `docker compose up -d --build frontend`.
- Outstanding from earlier phases and not affected by this work: human review of the Phase 4 RAG reference
  cases (30) and the Phase 5 agent evaluation cases (92), and real-world fall validation (UP-Fall). All
  evaluation results remain labelled draft.
- HealthMax remains an internal demonstration on synthetic data. It is not clinically validated and not
  production-ready.

Nothing was committed or pushed.
