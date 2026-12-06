# Phase 8.1 visual regression and screenshots

Screenshots of the anatomical 3D models across the app. Unless stated otherwise, they come from the final
production build with the real GPU (RTX 5050), signed in as the simulated-data demo account. "Before" images are
from Phase 8, when the organs were simple placeholder shapes.

All images are in [phase8-1-screenshots/](phase8-1-screenshots/) (Phase 8.1) and
[phase8-screenshots/](phase8-screenshots/) (Phase 8, before).

## Before and after

| View | Before (Phase 8, placeholder shapes) | After (Phase 8.1, anatomical models) |
| --- | --- | --- |
| Dashboard | ![before](phase8-screenshots/01-dashboard.png) | ![after](phase8-1-screenshots/01-dashboard-desktop.png) |
| Body explorer | ![before](phase8-screenshots/02-body-explorer.png) | ![after](phase8-1-screenshots/body-front.png) |
| Heart page | ![before](phase8-screenshots/03-organ-heart.png) | ![after](phase8-1-screenshots/organ-heart.png) |
| Kidneys page (no measurements) | ![before](phase8-screenshots/04-organ-kidneys-no-data.png) | ![after](phase8-1-screenshots/organ-kidneys.png) |

## The seven organ views (desktop, 1440 × 900)

| Organ | Screenshot | What it shows |
| --- | --- | --- |
| Brain | ![](phase8-1-screenshots/organ-brain.png) | Three-quarter view: frontal, parietal, temporal and occipital gyri, cerebellum, brainstem |
| Heart | ![](phase8-1-screenshots/organ-heart.png) | Ventricles, atria, aortic arch, pulmonary trunk and arteries (blue), superior vena cava |
| Lungs | ![](phase8-1-screenshots/organ-lungs.png) | Five lobes with fissures, trachea, main bronchi |
| Liver | ![](phase8-1-screenshots/organ-liver.png) | Large right lobe, left lobe, falciform ligament |
| Stomach | ![](phase8-1-screenshots/organ-stomach.png) | Fundus, body, antrum, pylorus |
| Kidneys | ![](phase8-1-screenshots/organ-kidneys.png) | Both kidneys, hilum facing the spine |
| Legs and muscles | ![](phase8-1-screenshots/organ-legs.png) | Gluteal, thigh and calf muscles with femur, patella, tibia, fibula; the card shows yesterday's step total |

## Full-body explorer

| View | Screenshot |
| --- | --- |
| Front | ![](phase8-1-screenshots/body-front.png) |
| Back | ![](phase8-1-screenshots/body-back.png) |
| Heart selected (detailed model loaded, others faded) | ![](phase8-1-screenshots/body-heart-selected.png) |
| Kidneys selected (viewed from the back automatically) | ![](phase8-1-screenshots/body-kidneys-selected-back.png) |
| Legs and muscles selected | ![](phase8-1-screenshots/body-legs-selected.png) |
| List view (accessible alternative) | ![](phase8-1-screenshots/body-list-view.png) |
| Dark theme | ![](phase8-1-screenshots/body-front-dark.png) |

## Tablet and mobile

| Size | Dashboard | Body explorer | Organ page (lungs) |
| --- | --- | --- | --- |
| Tablet 1024 × 768 | ![](phase8-1-screenshots/tablet-1024-dashboard.png) | ![](phase8-1-screenshots/tablet-1024-body.png) | ![](phase8-1-screenshots/tablet-1024-body-lungs.png) |
| Tablet 768 × 1024 | ![](phase8-1-screenshots/tablet-768-dashboard.png) | ![](phase8-1-screenshots/tablet-768-body.png) | ![](phase8-1-screenshots/tablet-768-body-lungs.png) |
| Phone 390 × 844 | ![](phase8-1-screenshots/phone-390-dashboard.png) | ![](phase8-1-screenshots/phone-390-body.png) | ![](phase8-1-screenshots/phone-390-body-lungs.png) |

On the phone body view, only the buttons that fit without overlapping are shown. The other parts are reachable
from the part buttons beside the view and the list view, and zooming in reveals them.

## Loading, error and fallback states

| State | How it was produced | Screenshot |
| --- | --- | --- |
| Loading | Brain model delayed 6 s | ![](phase8-1-screenshots/state-loading.png) |
| Load error with "Try again" | Liver file replaced with invalid data | ![](phase8-1-screenshots/state-error.png) |
| Missing file (labelled simplified shape) | Heart file answering 404 | ![](phase8-1-screenshots/state-missing-file.png) |
| No WebGL (flat illustration and list) | Browser started with WebGL disabled | ![](phase8-1-screenshots/state-no-webgl.png) |

The same four states are asserted in `tests/e2e/anatomy.spec.ts` and `tests/e2e/anatomy-no-webgl.spec.ts`.

## Automated visual regression (Phase 8 suite)

`npm run test:visual` (see [phase8-visual-regression.md](phase8-visual-regression.md)). Phase 8.1 changed three
baselines, `desktop-dashboard`, `dark-dashboard` and `phone-dashboard`, all for the same reason:

- the stage has a 3D view toolbar, which moves the organ switcher;
- the stage shows the educational note;
- the note under the stage carries the model credit and wraps to two lines (+16 px).

Each difference was inspected before the baselines were re-recorded on the production build.

| Run | Result |
| --- | --- |
| Before re-recording | 3 of 6 tests failed: the three dashboard screenshots, as described above; nothing else changed |
| After re-recording | 6 / 6 |
| Repeated twice, new accounts, a minute later | 12 / 12 |

Limits:

- The 3D canvas, and the toolbar drawn over it, are masked in these comparisons, because WebGL output differs
  between GPUs and drivers.
- The models' appearance is covered by the functional tests (every model loads and reaches "ready") and by the
  screenshots above, not by pixel comparison.
- Baselines exist for Windows only.
