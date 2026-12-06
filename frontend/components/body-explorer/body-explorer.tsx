"use client";

import { AnimatePresence, motion, useReducedMotion } from "framer-motion";
import { ArrowLeft, Box, List, RotateCcw, Sparkles } from "lucide-react";
import dynamic from "next/dynamic";
import { useRef, useState, useSyncExternalStore } from "react";
import { AnatomyFigure } from "@/components/anatomy/anatomy-figure";
import { Button } from "@/components/ui/button";
import { ErrorState, GLASS } from "@/components/ui/panel";
import { Segmented } from "@/components/ui/segmented";
import { cn } from "@/lib/utils";
import { AnatomyDiagram } from "./anatomy-diagram";
import type { Quality } from "./body-scene";
import { DetailPanel, MetricGlassCard, PartListView } from "./detail-panel";
import { detectGpu, noopSubscribe, type GpuTier } from "./gpu";
import { BODY_MODEL, PARTS, partById, type PartId } from "./parts";
import { useBodyData, useModelFiles } from "./use-body-data";
import { useViewer } from "./use-viewer";
import { ANATOMY_NOTE, AnatomyCredit, ModelStatusNote, ViewerToolbar } from "./viewer-controls";

// The 3D canvas (three.js + react-three-fiber) is the heaviest module on the page: load it only on the client,
// only when the explorer renders, with a visible loading state.
const BodyScene = dynamic(() => import("./body-scene"), {
  ssr: false,
  loading: () => <SceneLoading />,
});

function SceneLoading() {
  return (
    <div role="status" className="flex size-full items-center justify-center">
      <span className="sr-only">Loading the 3D body view…</span>
      <div className="size-40 animate-pulse rounded-full bg-linear-to-b from-white/70 to-mist/40" aria-hidden />
    </div>
  );
}

const mobileQuery = "(max-width: 767px)";
function useIsMobile() {
  return useSyncExternalStore(
    (cb) => {
      const m = window.matchMedia(mobileQuery);
      m.addEventListener("change", cb);
      return () => m.removeEventListener("change", cb);
    },
    () => window.matchMedia(mobileQuery).matches,
    () => false,
  );
}

// Default cards when nothing is selected: heart rate, blood pressure and oxygen saturation.
const DEFAULT_CARDS = ["heart_rate", "systolic_bp", "spo2"] as const;

export function BodyExplorer() {
  const { overview, insights, byType } = useBodyData();
  const models = useModelFiles();
  const isMobile = useIsMobile();
  const reducedMotion = !!useReducedMotion();
  const [selected, setSelected] = useState<PartId | null>(null);
  const [hovered, setHovered] = useState<PartId | null>(null);
  const [view, setView] = useState<"diagram" | "3d" | "list">("diagram");
  const [side, setSide] = useState<"front" | "back">("front");
  const hotspots = useRef<Partial<Record<PartId, HTMLElement | null>>>({});
  // null during server render; the real answer once on the client.
  // null during server render; afterwards none / software / hardware (see gpu.ts).
  const gpu = useSyncExternalStore<GpuTier | null>(noopSubscribe, detectGpu, () => null);
  const webgl = gpu === null ? null : gpu !== "none";

  // Phones and CPU-emulated WebGL get the light scene: no bloom, no transmission, render on demand.
  const quality: Quality = isMobile || gpu === "software" ? "light" : "high";
  const part = selected ? partById(selected) : null;
  const cardMetrics = (part ? part.metrics.filter((m) => m !== "diastolic_bp") : [...DEFAULT_CARDS]).slice(0, 3);
  const missing = models.data ? [BODY_MODEL, ...PARTS.map((p) => p.model)].filter((f) => !models.data[f]) : [];
  // Toolbar, reset and loading status; the file followed is the selected organ's detailed model, or the body.
  const viewer = useViewer(part && models.data?.[BODY_MODEL] ? part.model : BODY_MODEL);
  const subject = part ? `the ${part.label.toLowerCase()}` : "the body";
  const resetView = () => {
    setSelected(null);
    viewer.reset();
  };

  return (
    <section aria-labelledby="body-explorer-heading" className="card relative overflow-hidden">
      <div className="flex flex-wrap items-start justify-between gap-3 px-5 pt-5 sm:px-6">
        <div>
          <h2 id="body-explorer-heading" className="type-title text-2xl">Anatomy &amp; organs</h2>
          <p className="max-w-xl text-sm text-muted">
            {view === "diagram"
              ? "Select a glowing hotspot or choose a part to inspect its diagram and readings."
              : view === "3d"
                ? "Drag to rotate. Select a part to see the readings linked to it."
                : "Every part and its readings, as a list."}
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          {view === "diagram" && selected && (
            <Button variant="ghost" size="sm" onClick={() => setSelected(null)}>
              <ArrowLeft className="size-3.5" aria-hidden /> Full body
            </Button>
          )}
          {view === "3d" && webgl && (
            <Button variant="ghost" size="sm" onClick={resetView}>
              <RotateCcw className="size-3.5" aria-hidden /> Reset view
            </Button>
          )}
          {view === "3d" && webgl && (
            <Segmented
              kind="toggle"
              label="Side shown"
              options={[{ value: "front", label: "Front" }, { value: "back", label: "Back" }]}
              value={side}
              onChange={(v) => { setSide(v); setSelected(null); }}
            />
          )}
          <Segmented
            kind="toggle"
            label="Display as"
            options={[
              { value: "diagram", label: <><Sparkles className="size-3.5" aria-hidden /> Diagram</> },
              { value: "3d", label: <><Box className="size-3.5" aria-hidden /> 3D view</> },
              { value: "list", label: <><List className="size-3.5" aria-hidden /> List view</> },
            ]}
            value={view}
            onChange={setView}
          />
        </div>
      </div>

      {overview.error && <div className="px-6 pt-4"><ErrorState title="Your readings could not be loaded">Refresh the page to try again.</ErrorState></div>}

      {view === "list" ? (
        <div className="px-5 py-5 sm:px-6">
          <PartListView byType={byType} insights={insights.data} selected={selected} onSelect={setSelected} />
        </div>
      ) : (
        <div className="grid gap-4 p-3 sm:p-4 lg:grid-cols-[minmax(0,1fr)_22rem]">
          <div className="relative min-h-88 overflow-hidden rounded-2xl bg-surface/65 sm:min-h-120 lg:min-h-144">
            {/* Soft studio light behind the figure */}
            <div aria-hidden className="pointer-events-none absolute inset-x-[15%] top-[10%] bottom-[5%] rounded-full bg-mist/30 blur-3xl" />
            {view === "diagram" ? (
              <div
                className="absolute inset-0 flex items-center justify-center p-4 sm:p-6"
                data-model-status="ready"
                role="group"
                aria-label={`Anatomical diagram${part ? `, ${part.label} selected` : ""}. Use the buttons on each part, or the list view, to choose a part.`}
              >
                <AnimatePresence mode="wait" initial={false}>
                  {part ? (
                    <AnatomyDiagram key={`explorer-${part.id}`} mode="organ" part={part} className="max-h-full p-2 sm:p-6" />
                  ) : (
                    <AnatomyDiagram
                      key="explorer-body"
                      mode="body"
                      selectedPart={selected}
                      hoveredPart={hovered}
                      onSelectPart={setSelected}
                      onHoverPart={setHovered}
                    />
                  )}
                </AnimatePresence>
                {part && (
                  <button
                    type="button"
                    onClick={() => setSelected(null)}
                    className={cn("absolute bottom-3 left-3 z-10 inline-flex items-center gap-1.5 border px-3 py-1.5 text-xs font-medium shadow-card hover:bg-bg", GLASS, "rounded-full")}
                  >
                    <ArrowLeft className="size-3.5" aria-hidden /> Back to body
                  </button>
                )}
              </div>
            ) : (
            /* A labelled group, not an image: it contains the part buttons, which must stay reachable. */
            <div
              className="absolute inset-0"
              data-model-status={models.data?.[BODY_MODEL] ? (viewer.status ?? "loading") : "missing"}
              role="group"
              aria-label={`3D body model${part ? `, ${part.label} selected` : ""}. Use the buttons on each part, or the list view, to choose a part.`}
            >
              {webgl === false ? (
                <div className="mx-auto max-w-md p-4">
                  <p className="mb-2 text-sm text-muted">3D is not available in this browser, so a flat illustration is shown.</p>
                  {overview.data && <AnatomyFigure items={overview.data.items} />}
                </div>
              ) : webgl && models.data ? (
                <>
                  <div role="img" aria-label="Illustration of a human body with its organs. It is not your anatomy." className="absolute inset-0">
                  <BodyScene
                    key={viewer.attempt}
                    selected={selected}
                    hovered={hovered}
                    onSelect={setSelected}
                    onHover={setHovered}
                    quality={quality}
                    models={models.data}
                    reducedMotion={reducedMotion}
                    view={side}
                    hotspots={hotspots}
                    command={viewer.command}
                    resetToken={viewer.resetToken}
                    onStatus={viewer.setStatus}
                  />
                  </div>
                  <div className="absolute right-3 bottom-3 z-10 flex flex-col items-end gap-2">
                    <ModelStatusNote status={viewer.status} subject={subject} onRetry={viewer.retry} />
                    <ViewerToolbar subject={subject} onCommand={viewer.send} onReset={resetView} />
                  </div>
                  {/* Keyboard- and screen-reader-reachable buttons, moved over each part by the scene. */}
                  <div className="pointer-events-none absolute inset-0 overflow-hidden">
                    {PARTS.map((p) => (
                      <button
                        key={p.id}
                        ref={(el) => {
                          hotspots.current[p.id] = el;
                        }}
                        type="button"
                        aria-label={`${p.label}: show readings`}
                        aria-pressed={selected === p.id}
                        onClick={() => setSelected(p.id)}
                        onFocus={() => setHovered(p.id)}
                        onBlur={() => setHovered(null)}
                        onPointerEnter={() => setHovered(p.id)}
                        onPointerLeave={() => setHovered(null)}
                        style={{ visibility: "hidden" }}
                        className="pointer-events-auto absolute top-0 left-0 flex size-6 items-center justify-center rounded-full border border-white/80 bg-white/35 shadow-card backdrop-blur-sm transition-[scale] hover:scale-125 focus-visible:scale-125 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring aria-pressed:bg-white"
                      >
                        <span aria-hidden className="size-1.5 rounded-full bg-accent" />
                      </button>
                    ))}
                  </div>
                </>
              ) : (
                <SceneLoading />
              )}
            </div>
            )}

            {/* Floating frosted-glass cards (desktop); they follow the selected part. */}
            <div className="pointer-events-none absolute inset-0 hidden md:block">
              <AnimatePresence mode="popLayout">
                {cardMetrics.map((m, i) => {
                  const item = byType.get(m);
                  const pos = ["left-3 top-6", "right-3 top-16", "left-6 bottom-8"][i];
                  return (
                    <motion.div
                      key={`${selected ?? "none"}-${m}`}
                      className={cn("pointer-events-auto absolute w-52", pos)}
                      initial={reducedMotion ? false : { opacity: 0, y: 12, scale: 0.97 }}
                      animate={{ opacity: 1, y: 0, scale: 1 }}
                      exit={reducedMotion ? undefined : { opacity: 0, y: -8 }}
                      transition={{ type: "spring", stiffness: 260, damping: 26, delay: reducedMotion ? 0 : i * 0.06 }}
                    >
                      <MetricGlassCard type={m} item={item} diastolic={m === "systolic_bp" ? byType.get("diastolic_bp") : undefined} />
                    </motion.div>
                  );
                })}
                {part && part.metrics.length === 0 && (
                  <motion.div
                    key={`${selected}-empty`}
                    className="pointer-events-auto absolute top-6 left-3 w-56"
                    initial={reducedMotion ? false : { opacity: 0, y: 12 }}
                    animate={{ opacity: 1, y: 0 }}
                    exit={reducedMotion ? undefined : { opacity: 0 }}
                  >
                    <div className="rounded-2xl border border-white/60 bg-white/55 p-4 text-sm shadow-card backdrop-blur-xl dark:border-white/10 dark:bg-white/5">
                      <p className="text-xs text-muted">{part.label}</p>
                      <p className="mt-1 font-medium">No data available yet</p>
                    </div>
                  </motion.div>
                )}
              </AnimatePresence>
            </div>
          </div>

          <DetailPanel part={part} byType={byType} insights={insights.data} loading={overview.isLoading} onSelect={setSelected} modelFound={part ? !!models.data?.[part.model] : undefined} />
        </div>
      )}

      <div className="flex flex-wrap items-center justify-between gap-2 border-t border-line px-5 py-3 text-xs text-muted sm:px-6">
        <span>Informational only. Not a medical diagnosis. {ANATOMY_NOTE}</span>
        <AnatomyCredit className="basis-full" />
        {missing.length > 0 && (
          <span title={`Missing from frontend/public/models/: ${missing.join(", ")}`}>
            Simplified shapes shown where a model file is missing: <code className="font-mono">{missing.join(", ")}</code>
          </span>
        )}
      </div>
    </section>
  );
}
