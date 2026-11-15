"use client";

import { AnimatePresence, motion, useReducedMotion } from "framer-motion";
import { Box, List, RotateCcw } from "lucide-react";
import dynamic from "next/dynamic";
import { useRef, useState, useSyncExternalStore } from "react";
import { AnatomyFigure } from "@/components/anatomy/anatomy-figure";
import { Button } from "@/components/ui/button";
import { ErrorState } from "@/components/ui/panel";
import { cn } from "@/lib/utils";
import type { Quality } from "./body-scene";
import { DetailPanel, MetricGlassCard, PartListView } from "./detail-panel";
import { BODY_MODEL, PARTS, partById, type PartId } from "./parts";
import { useBodyData, useModelFiles } from "./use-body-data";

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

let webglSupport: boolean | undefined;
function hasWebGL(): boolean {
  if (webglSupport === undefined) {
    try {
      const c = document.createElement("canvas");
      webglSupport = !!(c.getContext("webgl2") || c.getContext("webgl"));
    } catch {
      webglSupport = false;
    }
  }
  return webglSupport;
}
const noopSubscribe = () => () => {};

// Default cards when nothing is selected: the three readings people look at most.
const DEFAULT_CARDS = ["heart_rate", "steps", "sleep_duration"] as const;

export function BodyExplorer() {
  const { overview, insights, byType } = useBodyData();
  const models = useModelFiles();
  const isMobile = useIsMobile();
  const reducedMotion = !!useReducedMotion();
  const [selected, setSelected] = useState<PartId | null>(null);
  const [hovered, setHovered] = useState<PartId | null>(null);
  const [view, setView] = useState<"3d" | "list">("3d");
  const hotspots = useRef<Partial<Record<PartId, HTMLElement | null>>>({});
  // null during server render; the real answer once on the client.
  const webgl = useSyncExternalStore<boolean | null>(noopSubscribe, hasWebGL, () => null);

  const quality: Quality = isMobile ? "light" : "high";
  const part = selected ? partById(selected) : null;
  const cardMetrics = (part ? part.metrics.filter((m) => m !== "diastolic_bp") : [...DEFAULT_CARDS]).slice(0, 3);
  const missing = models.data ? [BODY_MODEL, ...PARTS.map((p) => p.model)].filter((f) => !models.data[f]) : [];

  return (
    <section aria-labelledby="body-explorer-heading" className="relative overflow-hidden rounded-3xl border border-line bg-bg shadow-card">
      <div className="flex flex-wrap items-start justify-between gap-3 px-5 pt-5 sm:px-6">
        <div>
          <h2 id="body-explorer-heading" className="text-xl font-normal tracking-tight">Body explorer</h2>
          <p className="max-w-xl text-sm text-muted">
            {view === "3d" ? "Drag to rotate. Select a part to see the readings linked to it." : "Every part and its readings, as a list."}
          </p>
        </div>
        <div className="flex gap-2">
          {selected && view === "3d" && (
            <Button variant="ghost" size="sm" onClick={() => setSelected(null)}>
              <RotateCcw className="size-3.5" aria-hidden /> Reset view
            </Button>
          )}
          <div role="group" aria-label="Display as" className="flex rounded-full bg-surface p-1">
            <button type="button" aria-pressed={view === "3d"} onClick={() => setView("3d")} className={cn("inline-flex h-7 items-center gap-1.5 rounded-full px-3 text-xs whitespace-nowrap", view === "3d" ? "bg-bg font-medium shadow-card" : "text-muted")}>
              <Box className="size-3.5" aria-hidden /> 3D view
            </button>
            <button type="button" aria-pressed={view === "list"} onClick={() => setView("list")} className={cn("inline-flex h-7 items-center gap-1.5 rounded-full px-3 text-xs whitespace-nowrap", view === "list" ? "bg-bg font-medium shadow-card" : "text-muted")}>
              <List className="size-3.5" aria-hidden /> List view
            </button>
          </div>
        </div>
      </div>

      {overview.error && <div className="px-6 pt-4"><ErrorState title="Your readings could not be loaded">Refresh the page to try again.</ErrorState></div>}

      {view === "list" ? (
        <div className="px-5 py-5 sm:px-6">
          <PartListView byType={byType} insights={insights.data} selected={selected} onSelect={setSelected} />
        </div>
      ) : (
        <div className="grid gap-4 p-3 sm:p-4 lg:grid-cols-[minmax(0,1fr)_22rem]">
          <div className="relative min-h-88 overflow-hidden rounded-2xl bg-surface sm:min-h-120 lg:min-h-144">
            {/* Soft light behind the figure */}
            <div aria-hidden className="pointer-events-none absolute inset-x-[15%] top-[10%] bottom-[5%] rounded-full bg-mist/30 blur-3xl" />
            <div
              className="absolute inset-0"
              role="img"
              aria-label={`3D body model${part ? `, ${part.label} selected` : ""}. Use the buttons on each part, or the list view, to choose a part.`}
            >
              {webgl === false ? (
                <div className="mx-auto max-w-md p-4">
                  <p className="mb-2 text-sm text-muted">3D is not available in this browser, so a flat illustration is shown.</p>
                  {overview.data && <AnatomyFigure items={overview.data.items} />}
                </div>
              ) : webgl && models.data ? (
                <>
                  <BodyScene
                    selected={selected}
                    hovered={hovered}
                    onSelect={setSelected}
                    onHover={setHovered}
                    quality={quality}
                    models={models.data}
                    reducedMotion={reducedMotion}
                    hotspots={hotspots}
                  />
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
                        className="pointer-events-auto absolute top-0 left-0 flex size-6 items-center justify-center rounded-full border border-white/80 bg-white/35 shadow-sm backdrop-blur-sm transition-[scale] hover:scale-125 focus-visible:scale-125 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring aria-pressed:bg-white"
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
        <span>Informational only. Not a medical diagnosis. The 3D figure is an illustration, not your anatomy.</span>
        {missing.length > 0 && (
          <span title={`Add licensed files to frontend/public/models/: ${missing.join(", ")}`}>
            Placeholder shapes shown. Add models to <code className="font-mono">public/models/</code>: {missing.join(", ")}
          </span>
        )}
      </div>
    </section>
  );
}
