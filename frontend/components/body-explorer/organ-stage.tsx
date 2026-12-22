"use client";

import { AnimatePresence, motion, useReducedMotion } from "framer-motion";
import { ArrowUpRight, Box, Sparkles } from "lucide-react";
import dynamic from "next/dynamic";
import Link from "next/link";
import { useState, useSyncExternalStore } from "react";
import { AnatomyFigure } from "@/components/anatomy/anatomy-figure";
import { GLASS, Skeleton } from "@/components/ui/panel";
import { cn } from "@/lib/utils";
import type { MetricType, OverviewItem } from "@/types/health";
import { AnatomyDiagram } from "./anatomy-diagram";
import { LABEL, valueText } from "./detail-panel";
import { detectGpu, isMobileViewport, noopSubscribe, subscribeMobile, type GpuTier } from "./gpu";
import { PARTS, partById, type PartId } from "./parts";
import { useModelFiles } from "./use-body-data";
import { useViewer } from "./use-viewer";
import { ANATOMY_NOTE, ModelStatusNote, ViewerToolbar } from "./viewer-controls";

export type StageSelection = "body" | PartId;

// three.js is loaded only if the user switches from the studio diagram to interactive 3D.
const OrganScene = dynamic(() => import("./organ-scene"), { ssr: false, loading: () => <StageLoading /> });

function StageLoading() {
  return (
    <div role="status" className="flex size-full items-center justify-center">
      <span className="sr-only">Loading the 3D view…</span>
      <div className="size-56 animate-pulse rounded-full bg-linear-to-b from-white/70 to-mist/40" aria-hidden />
    </div>
  );
}

/**
 * Readings shown beside each selection on the stage.
 * Body overview and Heart highlight blood oxygen, blood pressure and heart rate;
 * other parts show their own linked measurements.
 */
const STAGE_METRICS: Partial<Record<StageSelection, MetricType[]>> = {
  body: ["spo2", "systolic_bp", "heart_rate"],
  heart: ["spo2", "systolic_bp", "heart_rate"],
};
const FALLBACK_LABEL: Partial<Record<MetricType, string>> = {
  spo2: "Oxygen saturation",
  heart_rate: "Heart rate",
  respiratory_rate: "Breathing rate",
};

/**
 * Floating card slots around the anatomical figure so they frame the diagram without covering it.
 */
const SLOTS = [
  { left: "2%", top: "4%" },
  { right: "2%", top: "6%" },
  { left: "2%", bottom: "22%" },
] as const;

function StageCard({
  type,
  item,
  diastolic,
  loading,
}: {
  type: MetricType;
  item?: OverviewItem;
  diastolic?: OverviewItem;
  loading: boolean;
}) {
  return (
    <div className={cn("border px-3 py-3 text-center shadow-card sm:px-4 sm:py-3.5", GLASS)}>
      <p className="text-[11px] font-medium text-muted">
        {FALLBACK_LABEL[type] ?? LABEL[type] ?? item?.metric.label ?? "Measurement"}
      </p>
      {loading ? (
        <Skeleton className="mx-auto mt-2 h-8 w-16" />
      ) : item?.latest ? (
        <>
          <p className="mt-0.5 font-display text-2xl leading-tight font-medium tracking-tight tabular-nums sm:text-[1.75rem]">
            {valueText(item, diastolic)}
          </p>
          <p className="text-[11px] text-muted">{item.metric.unit}</p>
          {item.latest.source === "simulated" && (
            <p className="mt-1 text-[10px] font-semibold text-warn">Simulated demo data</p>
          )}
        </>
      ) : (
        <p className="mt-1 text-sm font-medium">No data available yet</p>
      )}
    </div>
  );
}

/**
 * The dashboard's left stage: defaults to the studio translucent glass human body diagram (matching the
 * home overview), with one-click switching to Heart, Lungs, or Legs diagrams and an optional 3D view.
 */
export function OrganStage({
  selected,
  onSelect,
  byType,
  loading,
  className,
}: {
  selected: StageSelection;
  onSelect: (id: StageSelection) => void;
  byType: Map<string, OverviewItem>;
  loading: boolean;
  className?: string;
}) {
  const models = useModelFiles();
  const reduced = !!useReducedMotion();
  const isMobile = useSyncExternalStore(subscribeMobile, isMobileViewport, () => false);
  const gpu = useSyncExternalStore<GpuTier | null>(noopSubscribe, detectGpu, () => null);
  const [viewMode, setViewMode] = useState<"diagram" | "3d">("diagram");
  const [hoveredPart, setHoveredPart] = useState<PartId | null>(null);

  const part = selected === "body" ? partById("heart") : partById(selected);
  const metrics = (STAGE_METRICS[selected] ?? part.metrics.filter((m) => m !== "diastolic_bp")).slice(0, 3);
  const hasModel = !!models.data?.[part.model];
  const viewer = useViewer(part.model);
  const show3d = viewMode === "3d" && selected !== "body" && gpu && gpu !== "none";

  const switcherItems: { id: StageSelection; label: string; color: string }[] = [
    { id: "body", label: "Body", color: "#fc091d" },
    ...PARTS.map((p) => ({
      id: p.id as StageSelection,
      label: p.id === "legs" ? "Legs" : p.label,
      color: p.color,
    })),
  ];

  return (
    <section aria-label="Body part viewer" className={cn("relative flex min-w-0 flex-col gap-3", className)}>
      {/* Soft ambient studio wash behind the figure */}
      <div
        aria-hidden
        className="pointer-events-none absolute top-[14%] left-1/2 aspect-square w-[74%] -translate-x-1/2 rounded-full opacity-20 blur-3xl transition-colors duration-500"
        style={{ background: selected === "body" ? "#ff382e" : part.color }}
      />

      <div
        className="relative h-88 sm:absolute sm:inset-x-0 sm:top-0 sm:bottom-24 sm:h-auto"
        data-model-status={show3d ? (hasModel ? (viewer.status ?? "loading") : "missing") : "ready"}
      >
        {show3d && models.data ? (
          <div
            role="img"
            aria-label={`3D model of the human ${part.label.toLowerCase()} (illustration, not your anatomy). Drag to rotate, or use the view controls.`}
            className="size-full"
          >
            <OrganScene
              key={viewer.attempt}
              part={part}
              hasModel={hasModel}
              quality={isMobile || gpu === "software" ? "light" : "high"}
              background="transparent"
              fill={isMobile ? 1.45 : 1.05}
              command={viewer.command}
              resetToken={viewer.resetToken}
              reducedMotion={reduced}
              onStatus={viewer.setStatus}
            />
          </div>
        ) : viewMode === "3d" && gpu === "none" ? (
          <div className="mx-auto max-w-xs pt-2">
            {byType.size > 0 && <AnatomyFigure items={[...byType.values()]} />}
          </div>
        ) : (
          <AnimatePresence mode="wait" initial={false}>
            {selected === "body" ? (
              <AnatomyDiagram
                key="stage-body"
                mode="body"
                hoveredPart={hoveredPart}
                onSelectPart={(id) => onSelect(id)}
                onHoverPart={setHoveredPart}
                className="px-2 pt-1 pb-2"
              />
            ) : (
              <AnatomyDiagram
                key={`stage-${part.id}`}
                mode="organ"
                part={part}
                className="px-4 py-4 sm:px-8 sm:py-6"
              />
            )}
          </AnimatePresence>
        )}
      </div>

      {/* Floating frosted-glass cards: a row under the figure on phones, at the stage edges from sm up. */}
      <div className="relative grid grid-cols-3 gap-2 sm:static sm:contents" aria-live="polite">
        <AnimatePresence mode="popLayout" initial={false}>
          {metrics.map((m, i) => (
            <motion.div
              key={`${selected}-${m}`}
              className="sm:absolute sm:w-36 lg:w-40"
              style={isMobile ? undefined : SLOTS[i]}
              initial={reduced ? false : { opacity: 0, y: 14, scale: 0.96 }}
              animate={{ opacity: 1, y: 0, scale: 1 }}
              exit={reduced ? undefined : { opacity: 0, y: -8 }}
              transition={{ type: "spring", stiffness: 240, damping: 26, delay: reduced ? 0 : i * 0.06 }}
            >
              <StageCard
                type={m}
                item={byType.get(m)}
                diastolic={m === "systolic_bp" ? byType.get("diastolic_bp") : undefined}
                loading={loading}
              />
            </motion.div>
          ))}
        </AnimatePresence>
      </div>

      {/* Controls, part switcher and notes */}
      <div className="mt-auto grid justify-items-center gap-2 sm:absolute sm:inset-x-0 sm:bottom-0">
        {show3d && (
          <div className="flex flex-wrap items-center justify-center gap-2">
            {hasModel && (
              <ModelStatusNote status={viewer.status} subject={`the ${part.label.toLowerCase()}`} onRetry={viewer.retry} />
            )}
            <ViewerToolbar subject={`the ${part.label.toLowerCase()}`} onCommand={viewer.send} onReset={viewer.reset} />
          </div>
        )}
        <div className="flex max-w-full flex-wrap items-center justify-center gap-2">
          <div
            role="group"
            aria-label="Body part shown"
            className={cn("flex max-w-full gap-0.5 overflow-x-auto border p-1 shadow-card scrollbar-none", GLASS, "rounded-full")}
          >
            {switcherItems.map((item) => (
              <button
                key={item.id}
                type="button"
                aria-pressed={selected === item.id}
                onClick={() => onSelect(item.id)}
                className={cn(
                  "inline-flex h-8 shrink-0 items-center gap-1.5 rounded-full px-3.5 text-xs whitespace-nowrap transition-colors",
                  selected === item.id ? "bg-fg font-semibold text-bg shadow-sm" : "text-muted hover:text-fg",
                )}
              >
                <span aria-hidden className="size-1.5 rounded-full" style={{ background: item.color }} />
                {item.label}
              </button>
            ))}
          </div>
          {selected !== "body" && gpu && gpu !== "none" && (
            <div
              role="group"
              aria-label="Display mode"
              className={cn("flex gap-0.5 border p-1 shadow-card", GLASS, "rounded-full")}
            >
              <button
                type="button"
                aria-pressed={viewMode === "diagram"}
                onClick={() => setViewMode("diagram")}
                className={cn(
                  "inline-flex h-8 items-center gap-1 rounded-full px-2.5 text-xs transition-colors",
                  viewMode === "diagram" ? "bg-fg font-medium text-bg" : "text-muted hover:text-fg",
                )}
              >
                <Sparkles className="size-3" aria-hidden /> Diagram
              </button>
              <button
                type="button"
                aria-pressed={viewMode === "3d"}
                onClick={() => setViewMode("3d")}
                className={cn(
                  "inline-flex h-8 items-center gap-1 rounded-full px-2.5 text-xs transition-colors",
                  viewMode === "3d" ? "bg-fg font-medium text-bg" : "text-muted hover:text-fg",
                )}
              >
                <Box className="size-3" aria-hidden /> 3D
              </button>
            </div>
          )}
        </div>
        <p className="flex flex-wrap items-center justify-center gap-x-3 gap-y-0.5 text-center text-[11px] text-muted">
          <Link
            href={selected === "body" ? "/body" : `/body/${part.id}`}
            className="inline-flex items-center gap-0.5 font-medium text-trace hover:underline"
          >
            {selected === "body" ? "Open body explorer" : `Open ${part.label.toLowerCase()} dashboard`}{" "}
            <ArrowUpRight className="size-3" aria-hidden />
          </Link>
          <span>{ANATOMY_NOTE}</span>
        </p>
      </div>
    </section>
  );
}
