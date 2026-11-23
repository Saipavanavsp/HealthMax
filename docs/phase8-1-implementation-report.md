# Phase 8.1 implementation report: anatomical 3D models and body explorer

Date: 2026-11-17. Frontend only: no backend file, API contract, schema, authentication, authorization, consent or
access-control behaviour was changed, and no package was installed or upgraded. Nothing was committed or pushed.

Related: [phase8-1-model-assets.md](phase8-1-model-assets.md) (sources, licences, sizes),
[phase8-1-visual-regression.md](phase8-1-visual-regression.md) (screenshots), and the Phase 8 documents this
builds on.

## Outcome

### Fully completed

- **All seven organ views and the full body use anatomical models** from licensed, redistributable sources
  (BodyParts3D and the HuBMAP Human Reference Atlas, both CC BY 4.0; converted files CC BY-SA 4.0). The simple
  shapes remain only as a labelled fallback.
- **Organ coverage:**
  - Brain: gyri and sulci, cerebellum, brainstem.
  - Heart: atria, ventricles, aorta, pulmonary trunk and arteries, superior vena cava.
  - Lungs: five lobes, trachea, bronchi.
  - Liver: lobes and ligaments.
  - Stomach: fundus to pylorus.
  - Kidneys: both kidneys, with the hilum facing the spine.
  - Legs: quadriceps, hamstrings, adductors, calf, gluteal and shin muscles, with bones.
- **Full-body explorer:**
  - every organ in its true position inside a glass skin;
  - front and back views;
  - organ selection by hotspot, part buttons or list;
  - smooth camera focus, with the kidneys automatically viewed from the back;
  - the selected organ glows softly while the others stay visible, slightly faded;
  - its detailed model is loaded on demand and replaces the light version in place.
- **Viewer controls:**
  - drag to rotate, right-drag or two fingers to pan, kept within bounds;
  - zoom in and out, rotate left and right, and reset buttons; the mouse wheel still scrolls the page;
  - camera distance and angle limits;
  - reduced motion jumps instead of easing.
- **Loading, failure and fallback states:**
  - an announced loading message;
  - an error message with "Try again";
  - a labelled simplified shape when a file is missing;
  - a flat illustration and the list view without WebGL.
- **Metrics and provenance unchanged:**
  - the same backend endpoints;
  - "No data available yet" for the liver, stomach and kidneys, which HealthMax does not measure, as before;
  - "Simulated demo data" labels;
  - AI output still separate.
- **Required notes:** "3D anatomy is an educational visualization and does not represent a personalized medical
  scan." appears under every 3D view, with the model credit.
- **Rendering on demand only:** no frames are drawn while idle (measured: 0 draw calls in 3 s on hardware and
  software rendering).

### Partially completed

- **Heart great vessels.** They come from BodyParts3D and the heart from the HRA. The two are fitted into the same
  body, but the joins between them are approximate, not anatomically exact.
- **Back view.** It shows the back of the same anatomical body (organs and muscles seen from behind). There are no
  separate back-only regions such as spine or back muscles to select.
- **Materials.** Organs use smooth PBR colours (clearcoat and sheen), not photographic textures. Neither source
  provides textures.
- **Detail versus a commercial model.** The models are recognisable and anatomically sourced, but simplified for
  the browser (largest 96k triangles). Sculpted commercial models would show finer surface detail.

### Not completed

- Meshopt compression of the model files (3–4× smaller). It needs WebAssembly, which the production
  Content-Security-Policy would have to allow. That is your security decision, so it was left out.

## Model-loading architecture

```
public/models/*.glb ── HEAD check (useModelFiles, once per session)
        │
        ├─ body.glb ── AnatomicalBody (body-scene.tsx): skin (glass, not clickable) + light organs, true positions
        │                └─ selected organ → OrganModel(heart.glb …) at ANATOMY_LAYOUT position, replaces its light version
        └─ <organ>.glb ── OrganModel (anatomy-model.tsx) in OrganScene: dashboard stage and /body/<organ>
```

- **Loading:** `useAnatomyGltf` wraps drei's `useGLTF(url, false, false)`:
  - Draco and meshopt are off, so there is no decoder download and no WebAssembly;
  - each file is cached for the session, so choosing an organ again does not fetch it again;
  - nothing is preloaded: the body explorer fetches `body.glb` only, and the dashboard fetches the organ on its stage.
- **Materials:** `tissueMaterial` builds each structure's material from the model's colour (physical material with
  clearcoat and sheen on capable GPUs, standard material in light mode). Materials are disposed on unmount;
  geometry stays in the shared cache.
- **Failures:** `ModelErrorBoundary` catches a failed load and shows the labelled simplified shape. `useViewer` (on
  the page side) holds the status (`loading` / `ready` / `error`), shown by `ModelStatusNote`, and "Try again"
  clears the cached failure and remounts. The status is also published as `data-model-status` for tests.
- **Camera:**
  - `CameraCommands` applies the toolbar commands (zoom with clamped distance, rotate 30°) and keeps panning
    inside a box;
  - `CameraRig` and `ResetCamera` ease to the selected organ or the home view;
  - `CameraProbe` publishes `data-camera-distance` for tests.
- **Hotspots:**
  - DOM buttons are projected onto each organ whenever a frame is drawn, using fresh camera matrices;
  - they are placed in priority order, so they never overlap (at least 28 px apart);
  - parts whose button is hidden on a small screen stay reachable from the part buttons beside the view and from
    the list view.
- **Dashboard stage:** one canvas for every organ; switching swaps the model, not the WebGL context.
- **Quality tiers (unchanged):** high quality on real GPUs. On phones and software rendering, the light tier:
  - no transmission or contact shadow, pixel ratio 1;
  - drag-rotation off, so a touch drag scrolls the page instead of being captured; the toolbar buttons rotate and
    zoom instead.

  Without WebGL, the flat illustration and list view.

## Components and files

New:

| File | Purpose |
| --- | --- |
| `frontend/scripts/anatomy/build-models.mjs` | Builds the models from the downloaded sources (repeatable) |
| `frontend/public/models/*.glb` (8), `ATTRIBUTION.txt` | Models and their credit |
| `frontend/components/body-explorer/anatomy-layout.ts` | Generated true positions and sizes |
| `frontend/components/body-explorer/anatomy-model.tsx` | Loading, tissue materials, error boundary, status |
| `frontend/components/body-explorer/camera-commands.tsx` | Toolbar camera commands, pan limits, camera probe |
| `frontend/components/body-explorer/viewer-controls.tsx` | Toolbar, status note, educational note, model credit |
| `frontend/components/body-explorer/use-viewer.ts` | Page-side viewer state (commands, reset, status, retry) |
| `frontend/tests/unit/anatomy-models.test.ts` | 10 tests on the model files and layout |
| `frontend/tests/e2e/anatomy.spec.ts` | 9 end-to-end tests (loading, selection, controls, fallbacks, responsive, accessibility, requests) |
| `frontend/tests/e2e/anatomy-no-webgl.spec.ts` | Browser without WebGL |
| `docs/phase8-1-*.md`, `docs/phase8-1-screenshots/` (28 images) | Documentation |

Changed:

| File | Change |
| --- | --- |
| `body-explorer/body-scene.tsx` | Anatomical body from `body.glb`; on-demand detailed organ; selection glow and fading; hotspot projection with fresh matrices and collision-free placement; camera views per organ; pan, zoom and rotate limits; no bloom; placeholder body kept as the labelled fallback |
| `body-explorer/organ-scene.tsx` | Anatomical organ model, studio lighting and contact shadow, per-organ starting view (brain from three-quarters), toolbar commands, animated reset, no bloom |
| `body-explorer/organ-stage.tsx` | Single canvas across organs; cards at the stage edges, off the organ; toolbar, status and notes |
| `body-explorer/body-explorer.tsx` | Toolbar, status, "Reset view" always available, note and credit, honest missing-file message |
| `body-explorer/organ-dashboard.tsx` | Toolbar, status, missing-file message, note and credit; the headline card shows daily totals for counted measurements (it showed the last single record) |
| `body-explorer/parts.ts` | Preferred viewing side (kidneys from the back), organ starting view, hotspot anchors |
| `body-explorer/detail-panel.tsx` | Inline links underlined (WCAG 1.4.1) |
| `dashboard/dashboard-view.tsx` | Educational note and model credit |
| `tests/e2e/__screenshots__/win32/*` | Visual baselines re-recorded after review (see the visual-regression document) |

`@react-three/postprocessing` is no longer imported (bloom removed), so it no longer ships in the bundle. The
package is still listed in `package.json`; removing it is left to you.

## Performance

Production build (`next start`), Chromium, 1440 × 900, the simulated-data demo account. Hardware: NVIDIA RTX
5050 Laptop GPU (Direct3D 11). Software: SwiftShader, CPU-only WebGL, used as a stand-in for weak integrated
graphics.

| Measure | RTX 5050 | Software (SwiftShader) |
| --- | --- | --- |
| Body explorer, cold cache, navigation to body model ready | 1.07–1.30 s | 0.86–0.88 s |
| Select an organ in the body view, first time (download, parse, place) | 50–97 ms | 0.43–0.79 s |
| Same organ again (cached) | 52–73 ms | 0.04–0.63 s |
| Dashboard organ switch, first time (click to model ready) | 0.36–0.43 s (was 0.45–0.50 s before the single-canvas change) | 0.35–0.89 s |
| Draw calls per frame, body view | 70 (28 meshes, plus the glass skin's transmission pass) | not reliably measured* |
| Draw calls per frame, dashboard organ | 7–19 (its meshes plus the contact-shadow pass) | not reliably measured* |
| Draw calls while idle (3 s) | 0 | 0 |
| JS heap after viewing all seven organs | 40–54 MB | 38–51 MB |

\* With multi-second software frames, the per-frame counter straddled frames (it reported 43 calls for the
one-mesh stomach). The software timings are reliable; the software draw counts are not.

- **3D code:** the 3D chunk is now 965 kB raw (1,154 kB in Phase 8). Bloom and post-processing are gone and
  the GLB loader has been added. It still loads only on the dashboard and the body pages.
- **Model files:** 4.5 MB in total. Only the body (0.94 MB) or the organ on screen is downloaded.
- **GPU memory (estimate):** browsers expose no GPU memory figure. Vertex and index data are uploaded in their
  stored, quantised form, so the GPU holds about the size of each loaded file: 0.94 MB for the body plus
  0.02–1.16 MB per detailed organ, about 4.5 MB if every model is viewed. On top of that come a small environment
  map and, on high quality, one canvas-sized render target for the glass skin. Geometry stays cached for the
  session; materials are disposed when a view closes.
- **No RTX needed:** software rendering, the slowest case, stays usable (under 1 s per load, nothing rendered
  while idle).

## Test results (actual output, final code, 2026-11-17)

| Check | Result |
| --- | --- |
| TypeScript (`tsc --noEmit`) | pass |
| ESLint | pass, 0 problems |
| Unit tests (Vitest) | 64 / 64 (10 files; 10 new: model files and layout) |
| Production build | pass, 30 routes |
| End-to-end (Playwright, production build, real backend) | 18 / 18, three consecutive full runs (8 existing + 10 new) |
| Visual regression | 6 / 6; 12 / 12 on repeat after re-recording three changed dashboard baselines |
| Accessibility (axe-core, WCAG 2.x A/AA) | 0 violations on 23 pages × light and dark; also inside the e2e suite on the 3D pages, the list view, at phone size |
| Backend (PostgreSQL in Docker) | 272 / 272; no backend files changed |

The new end-to-end tests cover:

- **Model loading:** all seven organ models load (HTTP 200, status ready, no failed requests and no three.js or
  React errors), and the licence credit is shown.
- **Body explorer:** only `body.glb` up front; zoom; hotspot selection; the detailed heart fetched once and then
  reused; reset back to the home distance; back view; list view.
- **Reduced motion:** all seven hotspots appear after the one-step camera jump, at least 24 px apart; at phone
  size there is no overlap and every part is reachable.
- **Dashboard stage:** every organ loads, with one canvas throughout; keyboard and toolbar work.
- **Failure states:** a missing file shows the labelled shape; a corrupt file shows the error, and the retry works.
- **Responsive and accessibility:** at four sizes, no overflow and the toolbar and cards stay inside the window;
  axe finds no violations.
- **Requests:** no duplicate API requests.
- **No WebGL:** the flat illustration and list view appear, with no model downloads.

### Problems found by testing and fixed

1. **Infinite re-render loop** when a model reported "ready". The callback was recreated on every render. Now it
   reports once per model, and an unchanged status no longer re-renders.
2. **No hotspots in the back view with reduced motion.** They were projected with stale camera matrices after the
   one-step jump. Now the camera matrices are updated first. This would have left reduced-motion users with no
   clickable organs.
3. **Hotspots overlapping (WCAG 2.5.8):** first 24 px apart at desktop size, then fully overlapping on phones.
   They are now spread over each organ and placed without collisions.
4. **Inline links distinguished by colour only (WCAG 1.4.1)** in the part list. They are now underlined.
5. **Dashboard organ switch rebuilt the WebGL context each time.** Now one canvas is kept (about 20 % faster, and
   no context churn).
6. **Legs headline card showed the last single 30-minute step record (235) next to the day's total (6,978).** It
   now shows the latest day's total, as the rest of the page does.
7. **Test-design faults, fixed in the tests without loosening what they check:**
   - **Sign-in rate limit:** the new spec registered 14 accounts, and since signing up also signs in, it used up
     the 10 sign-ins allowed per minute and broke the next spec. It now uses one account.
   - **Counting:** the duplicate-request test counted the previous page's requests.
   - **Contrast timing:** axe measured a card mid-fade, so it now measures the settled page under reduced motion.

Known noise allowed in the error checks: a `THREE.Clock` deprecation warning that comes from @react-three/fiber 9
on three r187, not from HealthMax. It goes away with a fiber release that uses `THREE.Timer`. In the injected
corrupt-file test, the failed load also reaches the browser's error log; the page handles it.

## Remaining limitations

- **Generic body:** the models are of an adult male (both sources), simplified, untextured, and not personalised.
- **Heart vessel joins:** where the HRA heart meets the BodyParts3D vessels, the join is approximate.
- **Back view:** no separate back-of-body regions.
- **Hidden hotspots on phones:** in the whole-body view some parts' buttons are hidden; those parts are reachable
  from the buttons beside the view and the list view, and zooming in shows them.
- **Visual regression:** screens with the 3D canvas are masked, and only Windows baselines exist. Model rendering
  is checked by the functional tests and the screenshots.
- **Accessibility:** checked by axe and scripted keyboard paths, not with screen readers or by disabled users.
- **Docker image:** the frontend image on port 3000 still has the previous build until
  `docker compose up -d --build frontend`.
- **Carried over and unaffected:**
  - human review of the Phase 4 RAG cases (30) and the Phase 5 agent cases (92) is still outstanding;
  - real-world fall validation (UP-Fall) is still outstanding;
  - evaluation results remain draft;
  - HealthMax remains a demonstration on synthetic data: not clinically validated and not production-ready.
