# Phase 8 UI audit

Audit of the HealthMax frontend before the Phase 8 redesign, made on 2026-11-17 from the source and from a
crawl of every patient page at 1440 × 900 and 390 × 844 against the local Docker stack (simulated data only).

Note on naming: `phase8-repository-audit.md` and `phase8-ci-activation-plan.md` already exist and cover
repository and CI work. The UI redesign documents are the `phase8-ui-*`, `phase8-design-system`,
`phase8-implementation-report` and `phase8-visual-regression` files.

## Stack

- Next.js 16.4 (App Router, Turbopack, `cacheComponents`), React 19, TypeScript, Tailwind CSS 4 (tokens in
  `frontend/app/globals.css`, no config file).
- Data: TanStack Query over `lib/api-client.ts` (same-origin `/api/v1` rewrite, HttpOnly refresh cookie),
  live updates through `lib/event-stream.ts` and `LiveProvider`.
- Charts: Recharts (`components/charts/trend-chart.tsx`) and a hand-drawn SVG sparkline.
- 3D: three, @react-three/fiber, @react-three/drei, @react-three/postprocessing (already installed).
- Motion: framer-motion. Primitives: radix-ui, lucide-react, class-variance-authority.
- Tests: Vitest + Testing Library (9 files, 54 tests), Playwright (7 spec files, 8 tests).

## Pages (27 routes)

| Area | Route | Component | State before Phase 8 |
| --- | --- | --- | --- |
| Public | `/` | `app/page.tsx` | Landing page; fine |
| Auth | `/login`, `/register` | `components/auth/*` | Fine; plain |
| Overview | `/dashboard` | `dashboard/dashboard-view.tsx` | Redesigned earlier the same day (organ stage, title, trends); lower half still the older card grid |
| Overview | `/care` | `care/care-view.tsx` | Works; cards are dense text, quick links use the old small radius |
| Health | `/body`, `/body/[part]` | `body-explorer/organ-dashboard.tsx` | Works; hero differs from the dashboard stage |
| Health | `/monitoring` | `monitoring/monitoring-view.tsx` | Complete; filter row uses native selects and an old segmented control |
| Health | `/activity`, `/fall-detection`, `/anomalies` | `ml/*-view.tsx` | Complete; old radii in places |
| Records | `/documents`, `/documents/[id]/view`, `/documents/search`, `/knowledge` | `documents/*` | Complete (drag-and-drop upload with progress); most old-radius usage is here |
| Records | `/reports` | `agents/reports-view.tsx` | Complete; narrow left column, large empty area |
| Assistant | `/assistant`, `/assistant/history` | `agents/assistant-view.tsx` | Works; reads as a form, not a conversation (no avatars, flat bubbles, suggestions inside an empty-state box) |
| Assistant | `/agents`, `/agents/approvals`, `/agents/performance`, `/agents/runs/[id]` | `agents/*` | Complete |
| Assistant | `/models`, `/models/evaluation` | `ml/model-*-view.tsx` | Complete; `/models` overflows by 7 px at 390 px |
| People | `/notifications` | `notifications/notifications-view.tsx` | Complete; severity is icon + label (not colour alone) |
| Account | `/settings`, `/admin` | `settings/*`, `admin/*` | Complete |

All Phase 1–7 features are present and are kept.

## Design problems found

1. **Two generations of styling.** 33 component files still use `rounded-md`, `rounded-lg`, bare `rounded`
   or `shadow-sm` (most in `knowledge-view`, `result-view`, `trend-chart`, `assistant-view`, `activity-view`)
   next to the newer `rounded-2xl` / `rounded-3xl` cards.
2. **No written type scale.** Page titles, section titles and metric numbers pick sizes and weights per file
   (`font-semibold`, `font-medium`, `font-normal` section headings all occur).
3. **Three card recipes** (Panel, MetricCard, hand-written `rounded-3xl border bg-bg` sections).
4. **Three segmented-control implementations** (dashboard, monitoring, notifications) with different shapes.
5. **Sidebar.** Icon rail that expands over the content on hover: labels are invisible until then, there is
   no way to keep it open, tooltips are native `title` attributes, and on a 900 px tall screen the sign-out
   button and theme switch are pushed to the very bottom edge.
6. **Top bar.** No theme switch (it sits at the bottom of the rail).
7. **Assistant** lacks a conversational layout.
8. **Documents.** Functionally complete (drag-and-drop upload, per-file progress, processing status, viewer
   with citation highlights); only the old radii and small controls need attention. The upload panel is
   hidden until the account allows AI processing, which is intended.
9. **No toast or dialog primitive**; confirmations are inline (acceptable, kept), success messages are inline
   text only.
10. **Fonts.** Playfair Display is still downloaded but no longer used after the display-face change.
11. **Phone overflow** of 7 px on `/models`.

## Components to reuse as they are

`lib/api-client.ts`, `lib/event-stream.ts`, all `services/*`, `AuthProvider`, `LiveProvider`,
`patient-scope.tsx`, `TrendChart` / `TrendTable`, `Sparkline`, `SourceBadge`, `HealthStatusIndicator`,
`RunProgress`, `ResultView`, `SafetyPanel`, `ApprovalPanel`, `TracePanel`, the document viewer, the whole
body explorer (`body-scene`, `organ-scene`, `organ-stage`, `detail-panel`, `gpu.ts`), and every form
(validation and submission logic unchanged).

## Components to improve

| Component | Change |
| --- | --- |
| `globals.css` | Complete semantic tokens (elevated surface, chart series, burgundy, slate), type utilities |
| `ui/panel.tsx` | One card recipe; shared `Segmented` control |
| `ui/button.tsx`, `ui/form.tsx` | Press feedback, consistent focus and sizes |
| `app-shell.tsx` | Collapsible sidebar with pin, tooltips, active indicator; theme switch in the top bar |
| `health/metric-card.tsx` | Shared card recipe |
| `agents/assistant-view.tsx` | Conversational layout |
| `documents/documents-view.tsx` | Radius scale, deletion toast |
| `care/care-view.tsx`, `notifications-view.tsx`, `reports-view.tsx`, `monitoring-view.tsx` | Shared controls and layout polish |
| Legacy radius / shadow classes in 33 files | Normalise to the token scale |

## Stages

1. UI audit and design system (this document, `phase8-design-system.md`, tokens, primitives).
2. Application shell.
3. Main dashboard.
4. Monitoring and analytics.
5. 3D body explorer and organ dashboards.
6. AI assistant.
7. Documents and reports.
8. Care team and notifications.
9. Responsive layouts and accessibility.
10. Performance and visual regression.
11. Full frontend regression.

Checks after each stage: `tsc --noEmit`, `eslint .`, `vitest run`; Playwright and `next build` at the
milestones recorded in `phase8-implementation-report.md`.

## Baseline before Stage 1

- TypeScript: pass. ESLint: pass. Vitest: 54 / 54 pass.
- Playwright (against the dev server, real backend): 7 / 8 pass. The one failure
  (`auth-flow.spec.ts`, heading containing the user's name) was caused by the dashboard title change made
  earlier the same day and is fixed in Stage 1 by making the personal greeting the page heading again.
