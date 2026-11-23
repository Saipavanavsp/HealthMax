"use client";

import { AnimatePresence, motion, useReducedMotion } from "framer-motion";
import { ArrowUpRight } from "lucide-react";
import dynamic from "next/dynamic";
import Link from "next/link";
import { useSyncExternalStore } from "react";
import { useViewer } from "./use-viewer";
import { ANATOMY_NOTE, ModelStatusNote, ViewerToolbar } from "./viewer-controls";
import { AnatomyFigure } from "@/components/anatomy/anatomy-figure";
import { GLASS, Skeleton } from "@/components/ui/panel";
import { cn } from "@/lib/utils";
import type { MetricType, OverviewItem } from "@/types/health";
import { LABEL, valueText } from "./detail-panel";
import { detectGpu, isMobileViewport, noopSubscribe, subscribeMobile, type GpuTier } from "./gpu";
import { PARTS, partById, type PartId } from "./parts";
import { useModelFiles } from "./use-body-data";

// three.js is the heaviest module on the page: client only, loaded when the stage renders.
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
 * Readings shown beside each part on the stage. The heart, as the dashboard's default view, also carries
 * blood oxygen; every other part shows exactly the measurements linked to it in parts.ts (none: "No data").
 */
const STAGE_METRICS: Partial<Record<PartId, MetricType[]>> = { heart: ["spo2", "systolic_bp", "heart_rate"] };
const FALLBACK_LABEL: Partial<Record<MetricType, string>> = { spo2: "Oxygen saturation", heart_rate: "Heart rate", respiratory_rate: "Breathing rate" };

/**
 * Card positions on larger screens, at the edges of the stage so they never sit on the organ (which is drawn a
 * little smaller than the stage for that reason). Phones show the cards as a row under the organ instead.
 */
const SLOTS = [
  { left: "0%", top: "3%" },
  { right: "0%", top: "3%" },
  { left: "0%", bottom: "24%" },
] as const;

function StageCard({ type, item, diastolic, loading }: { type: MetricType; item?: OverviewItem; diastolic?: OverviewItem; loading: boolean }) {
  return (
    <div className={cn("border px-3 py-3 text-center shadow-card sm:px-5 sm:py-4", GLASS)}>
      <p className="text-[11px] text-muted">{FALLBACK_LABEL[type] ?? LABEL[type] ?? item?.metric.label ?? "Measurement"}</p>
      {loading ? (
        <Skeleton className="mx-auto mt-2 h-8 w-16" />
      ) : item?.latest ? (
        <>
          <p className="mt-0.5 font-display text-2xl leading-tight font-medium tracking-tight tabular-nums sm:text-[1.75rem]">{valueText(item, diastolic)}</p>
          <p className="text-[11px] text-muted">{item.metric.unit}</p>
          {item.latest.source === "simulated" && <p className="mt-1 text-[10px] font-semibold text-warn">Simulated demo data</p>}
        </>
      ) : (
        <p className="mt-1 text-sm font-medium">No data available yet</p>
      )}
    </div>
  );
}

/**
 * The dashboard's left stage: one large anatomical organ with floating frosted cards that follow the chosen part.
 * Values come from /health/overview only. Parts without a data source say so instead of showing numbers.
 */
export function OrganStage({
  selected,
  onSelect,
  byType,
  loading,
  className,
}: {
  selected: PartId;
  onSelect: (id: PartId) => void;
  byType: Map<string, OverviewItem>;
  loading: boolean;
  className?: string;
}) {
  const models = useModelFiles();
  const reduced = !!useReducedMotion();
  const isMobile = useSyncExternalStore(subscribeMobile, isMobileViewport, () => false);
  // null during server render; afterwards none / software / hardware (see gpu.ts).
  const gpu = useSyncExternalStore<GpuTier | null>(noopSubscribe, detectGpu, () => null);
  const part = partById(selected);
  const metrics = (STAGE_METRICS[selected] ?? part.metrics.filter((m) => m !== "diastolic_bp")).slice(0, 3);
  const hasModel = !!models.data?.[part.model];
  const viewer = useViewer(part.model);

  return (
    <section aria-label="Body part viewer" className={cn("relative flex min-w-0 flex-col gap-3", className)}>
      {/* Soft light in the part's colour behind the organ (the canvas is transparent). */}
      <div
        aria-hidden
        className="pointer-events-none absolute top-[18%] left-1/2 aspect-square w-[70%] -translate-x-1/2 rounded-full opacity-20 blur-3xl transition-colors duration-500"
        style={{ background: part.color }}
      />

      <div
        role="img"
        aria-label={`3D model of the human ${part.label.toLowerCase()} (illustration, not your anatomy). Drag to rotate, or use the view controls.`}
        className="relative h-80 sm:absolute sm:inset-x-0 sm:top-0 sm:bottom-24 sm:h-auto"
        data-model-status={hasModel ? (viewer.status ?? "loading") : "missing"}
      >
        {gpu === "none" ? (
          <div className="mx-auto max-w-xs pt-2">{byType.size > 0 && <AnatomyFigure items={[...byType.values()]} />}</div>
        ) : gpu && models.data ? (
          <OrganScene
            // One canvas for every organ: switching swaps the model, not the WebGL context (a new context per switch
            // cost ~450 ms and recompiled every shader). A retry after a failed load starts a fresh one.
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
        ) : (
          <StageLoading />
        )}
      </div>

      {/* Floating cards: a row under the organ on phones, at the stage edges from sm up. */}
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
              transition={{ type: "spring", stiffness: 240, damping: 26, delay: reduced ? 0 : i * 0.07 }}
            >
              <StageCard type={m} item={byType.get(m)} diastolic={m === "systolic_bp" ? byType.get("diastolic_bp") : undefined} loading={loading} />
            </motion.div>
          ))}
          {metrics.length === 0 && (
            <motion.div
              key={`${selected}-empty`}
              className="col-span-3 sm:absolute sm:w-52"
              style={isMobile ? undefined : SLOTS[0]}
              initial={reduced ? false : { opacity: 0, y: 14 }}
              animate={{ opacity: 1, y: 0 }}
              exit={reduced ? undefined : { opacity: 0 }}
            >
              <div className={cn("border px-5 py-4 shadow-card", GLASS)}>
                <p className="text-[11px] text-muted">{part.label}</p>
                <p className="mt-0.5 text-sm font-medium">No data available yet</p>
                <p className="mt-1 text-xs text-muted">{part.summary}</p>
              </div>
            </motion.div>
          )}
        </AnimatePresence>
      </div>

      {/* Controls, part switcher and notes. Plain buttons, in tab order, so the stage never depends on the 3D view. */}
      <div className="mt-auto grid justify-items-center gap-2 sm:absolute sm:inset-x-0 sm:bottom-0">
        {gpu && gpu !== "none" && (
          <div className="flex flex-wrap items-center justify-center gap-2">
            {hasModel && <ModelStatusNote status={viewer.status} subject={`the ${part.label.toLowerCase()}`} onRetry={viewer.retry} />}
            <ViewerToolbar subject={`the ${part.label.toLowerCase()}`} onCommand={viewer.send} onReset={viewer.reset} />
          </div>
        )}
        <div role="group" aria-label="Body part shown" className={cn("flex max-w-full gap-0.5 overflow-x-auto border p-1 shadow-card scrollbar-none", GLASS, "rounded-full")}>
          {PARTS.map((p) => (
            <button
              key={p.id}
              type="button"
              aria-pressed={selected === p.id}
              onClick={() => onSelect(p.id)}
              className={cn(
                "inline-flex h-8 shrink-0 items-center gap-1.5 rounded-full px-3 text-xs whitespace-nowrap transition-colors",
                selected === p.id ? "bg-fg font-semibold text-bg" : "text-muted hover:text-fg",
              )}
            >
              <span aria-hidden className="size-1.5 rounded-full" style={{ background: p.color }} />
              {p.id === "legs" ? "Legs" : p.label}
            </button>
          ))}
        </div>
        <p className="flex flex-wrap items-center justify-center gap-x-3 gap-y-0.5 text-center text-[11px] text-muted">
          <Link href={`/body/${part.id}`} className="inline-flex items-center gap-0.5 font-medium text-trace hover:underline">
            Open {part.label.toLowerCase()} dashboard <ArrowUpRight className="size-3" aria-hidden />
          </Link>
          {models.data && !hasModel && gpu !== "none" && (
            <span>
              Simplified shape: <code className="font-mono">public/models/{part.model}</code> is missing.
            </span>
          )}
          <span>{ANATOMY_NOTE}</span>
        </p>
      </div>
    </section>
  );
}
