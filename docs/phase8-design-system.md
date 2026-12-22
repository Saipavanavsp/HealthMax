# Phase 8 design system

The HealthMax visual language: a light, spacious medical dashboard with frosted surfaces, near-black ink,
one geometric display face and a tightly rationed red. The BioTrack dashboard concept is the inspiration for
the composition (large organ, floating glass cards, oversized title); no assets, code, names or branding are
taken from it.

Everything here is implemented in `frontend/app/globals.css` (tokens and utilities) and
`frontend/components/ui/*` (primitives). Pages should use these and not invent their own values.

## Colour tokens

Semantic CSS variables, each with a light and a dark value, exposed to Tailwind as `bg-*`, `text-*`,
`border-*` classes.

| Role | Token | Light | Dark | Notes |
| --- | --- | --- | --- | --- |
| Page background | `--canvas` | `#f0f2f5` | `#000000` | Two soft washes sit on top (`--wash-warm`, `--wash-cool`) |
| Surface (cards) | `--bg` | `#ffffff` | `#0d0d0f` | Used at 88 % opacity by the `card` utility |
| Subtle fill | `--surface`, `--surface-2` | `#f4f6f9`, `#e6eaf0` | `#17171a`, `#222226` | Inside cards: chips, table stripes, tracks |
| Elevated surface | `--elevated`, `--elevated-line` | white 62 % / 70 % | white 5 % / 10 % | Floating glass (`glass` utility) |
| Primary text | `--fg` | `#1a1a2e` | `#f1f1f3` | |
| Secondary text | `--muted` | `#5f6673` | `#a9a8b6` | 5.2:1 on the light canvas |
| Border | `--line` | `#e5e8ee` | `#26262b` | |
| Primary action | `--brand`, `--brand-fg` | `#1a1a2e` / white | `#f1f1f3` / `#0a0307` | Buttons are ink, not red |
| Accent | `--accent`, `--accent-soft` | `#fc091d`, `#fde4e6` | `#ff3445`, `#3a1419` | Marks and indicators only, never small text |
| Links | `--trace` | `#8e1d2a` | `#f0a7b0` | |
| Focus ring | `--ring` | `#b7262d` | `#ff6b78` | 2 px outline, 2 px offset, on every focusable element |
| Success / normal | `--ok` | `#0b7a70` | `#4cc28a` | |
| Warning / low | `--warn` | `#c2570c` | `#e6b04a` | Also marks simulated data |
| Critical / high | `--danger` | `#c8102e` | `#ff6b78` | |
| Decorative | `--mist`, `--lavender`, `--burgundy`, `--slate` | `#b4cddc`, `#ada4b1`, `#562b37`, `#7d8095` | darker equivalents | Washes, bands, fills. `--slate` is below AA for small text; do not use it for text |
| Chart ink | `--chart-line`, `--chart-muted`, `--chart-grid`, `--chart-band` | | | Single-series charts |
| Chart series | `--chart-1` … `--chart-5` | red, ink, blue, plum, ochre | lighter equivalents | Multi-series charts, in this order |
| Threshold zones | `--zone-ok`, `--zone-low`, `--zone-high` | | | Always with a text legend |

Rules:

- Red is rationed: the heart-rate line, the logo mark, the active-page marker and unread counts. Status never
  relies on colour alone; every status has a word or an icon with a label.
- Simulated values are always labelled in words ("Simulated demo data" / "Simulated").

## Typography

| Role | Utility | Face | Typical size |
| --- | --- | --- | --- |
| Display heading | `type-display` | Outfit 300, −0.03em | `text-6xl` to `text-[5.25rem]` (dashboard title, organ names) |
| Page heading | `type-title` (default for `h1`) | Outfit 400 | `text-3xl`, `sm:text-[2.5rem]` via `PageHeader` |
| Section heading | `type-section` | Public Sans 600, 18 px | Panel titles |
| Body | default | Public Sans 400 | 14–16 px |
| Small label | `type-label` | Public Sans, 12 px, muted | Captions above values, table headers |
| Metric number | `type-metric` | Outfit 500, tabular figures | `text-2xl` to `text-4xl` |

Outfit and Public Sans are loaded with `next/font` (self-hosted at build time). Playfair Display was removed.

## Shape, spacing, elevation

- Radii: cards and panels 24 px (`card`, `glass`); controls and inline boxes 12 px (`rounded-xl`); nested
  boxes 16 px (`rounded-2xl`); buttons, chips and segmented controls are pills. The older `rounded-md`,
  `rounded-lg` and bare `rounded` were normalised to this scale.
- Spacing: 24 px between cards (32 px on large screens), 20–24 px card padding, 8 px inside control groups.
- Elevation: one soft shadow (`--shadow-card`). No stacked shadows.
- Width: content is capped at `max-w-7xl`.

## Surfaces and primitives

| Primitive | Where | Use |
| --- | --- | --- |
| `card` utility, `Panel` | `ui/panel.tsx` | Every titled working surface. `variant="glass"` for panels beside the 3D stage |
| `glass` utility (`GLASS`) | `globals.css` | Floating cards over the 3D views, the sidebar, menus |
| `Button` | `ui/button.tsx` | primary (ink), secondary, ghost, danger, link; sizes sm 32 px, md 40 px, lg 48 px; `pressable` feedback |
| `Segmented` | `ui/segmented.tsx` | One pill control for ranges (`kind="radio"`) and view switches (`kind="toggle"`) |
| `Input`, `Select`, `Field`, `FormError`, `FormSuccess` | `ui/form.tsx` | 40 px controls, 12 px radius, error text wired to the field |
| `Badge` | `ui/panel.tsx` | neutral, ok, warn, danger, trace; always carries text |
| `EmptyState`, `ErrorState`, `LoadingState`, `Skeleton`, `PermissionDenied` | `ui/panel.tsx` | Every data view has all three states |
| `Toast` | `ui/toast.tsx` | Short confirmations after an action; announced politely |
| `MetricCard` | `health/metric-card.tsx` | Latest value, unit, comparison, sparkline, time, source |
| `TrendChart`, `TrendTable`, `Sparkline` | `charts/*` | Every chart has a table twin |
| `PageHeader` | `page-header.tsx` | Page title, lead paragraph, actions |

## Motion

- Transitions are 120–200 ms on colour, opacity and scale; cards enter with a short spring (framer-motion).
- Nothing loops except loading indicators. The 3D views do not auto-rotate.
- `prefers-reduced-motion`: CSS transitions drop to 0 ms and framer-motion entrances are skipped
  (`useReducedMotion`); the camera jumps instead of easing.

## Data honesty rules (carried over from Phases 1–7)

- Only values returned by the backend are shown. No placeholder numbers.
- Every measurement shows its source: measured, entered by hand, simulated or model estimate.
- Thresholds are "highlight thresholds": reminders, not clinical limits.
- Fall-like events are never called falls; AI output is labelled as model output and kept apart from
  measurements.
- Where HealthMax records nothing (liver, stomach, kidneys), the interface says "No data available yet".
