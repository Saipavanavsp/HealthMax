"use client";

import { useQueries, useQuery } from "@tanstack/react-query";
import { motion, useReducedMotion } from "framer-motion";
import { ArrowLeft, Box, ClipboardList, Gauge, Sparkles } from "lucide-react";
import dynamic from "next/dynamic";
import Image from "next/image";
import Link from "next/link";
import { notFound, useParams } from "next/navigation";
import { useState, useSyncExternalStore } from "react";
import { Sparkline } from "@/components/charts/sparkline";
import { TrendTable } from "@/components/charts/trend-chart";
import { Badge, EmptyState, ErrorState, GLASS, Panel, Skeleton } from "@/components/ui/panel";
import { formatValue, SOURCE_SHORT } from "@/lib/metrics";
import { cn, formatDate, formatDateTime } from "@/lib/utils";
import { agentService } from "@/services/agents";
import { healthService } from "@/services/health";
import { mlService } from "@/services/ml";
import type { ReportType } from "@/types/agents";
import { latestDailyTotal } from "@/components/health/metric-card";
import { SourceBadge } from "@/components/health/source-badge";
import type { Measurement, MetricType, OverviewItem, Threshold } from "@/types/health";
import type { Evaluations } from "@/types/ml";
import { AnatomyDiagram } from "./anatomy-diagram";
import { detectGpu, noopSubscribe, type GpuTier } from "./gpu";
import { PARTS, type BodyPart, type PartId } from "./parts";
import { useBodyData, useModelFiles } from "./use-body-data";
import { useViewer } from "./use-viewer";
import { ANATOMY_NOTE, AnatomyCredit, ModelStatusNote, ViewerToolbar } from "./viewer-controls";

const OrganScene = dynamic(() => import("./organ-scene"), {
  ssr: false,
  loading: () => (
    <div role="status" className="flex size-full items-center justify-center">
      <span className="sr-only">Loading the 3D organ…</span>
      <div className="size-48 animate-pulse rounded-full bg-mist/40" aria-hidden />
    </div>
  ),
});
const TrendChart = dynamic(() => import("@/components/charts/trend-chart").then((m) => m.TrendChart), {
  ssr: false,
  loading: () => <Skeleton className="h-60" />,
});

// Which report types summarise this part's readings, and which models analyse them. Parts without
// measurements have none: nothing is attributed to them that HealthMax does not actually produce.
const REPORT_TYPES: Record<PartId, ReportType[]> = {
  heart: ["daily", "weekly", "monthly", "anomaly", "combined"],
  lungs: ["daily", "weekly", "monthly", "anomaly", "combined"],
  legs: ["activity", "daily", "weekly", "monthly", "combined"],
};
const MODELS: Record<PartId, ("anomaly" | "har" | "fall")[]> = {
  heart: ["anomaly"],
  lungs: ["anomaly"],
  legs: ["har", "fall"],
};
const REPORT_LABEL: Record<ReportType, string> = {
  daily: "Daily",
  weekly: "Weekly",
  monthly: "Monthly",
  activity: "Activity",
  anomaly: "Unusual changes",
  document_research: "Documents",
  combined: "Combined",
};
const RANGES = [7, 30, 90] as const;
const pct = (v: number | null | undefined) => (v === null || v === undefined ? "—" : `${Math.round(v * 100)}%`);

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

export function OrganDashboard() {
  const params = useParams<{ part: string }>();
  const part = PARTS.find((p) => p.id === params.part);
  if (!part) notFound();
  return <OrganView part={part} />;
}

function OrganView({ part }: { part: BodyPart }) {
  const { byType, overview } = useBodyData();
  const models = useModelFiles();
  const isMobile = useIsMobile();
  const gpu = useSyncExternalStore<GpuTier | null>(noopSubscribe, detectGpu, () => null);
  const quality = isMobile || gpu === "software" ? "light" : "high";
  const reduced = !!useReducedMotion();
  const [viewMode, setViewMode] = useState<"diagram" | "3d">("diagram");
  const metrics = part.metrics.filter((m) => m !== "diastolic_bp");
  const headline = metrics[0] ? byType.get(metrics[0]) : undefined;
  const viewer = useViewer(part.model);
  const show3d = viewMode === "3d" && gpu && gpu !== "none";

  return (
    <div className="grid gap-6">
      <Link href="/body" className="inline-flex w-fit items-center gap-1.5 text-sm text-muted hover:text-fg">
        <ArrowLeft className="size-4" aria-hidden /> All body parts
      </Link>

      {/* Hero: the organ diagram (or 3D model) on the left, the title and key numbers on the right */}
      <section className="grid items-center gap-6 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.1fr)]" aria-labelledby="organ-title">
        {/* overflow-x-clip: the rotated halo ring's corners reach ~6 px past a 390 px phone screen (a 25° turn widens
            its box by a third), which made the whole page scroll sideways. Clip sideways only; no scroll container. */}
        <div className="relative h-88 overflow-x-clip sm:h-[29rem]">
          {/* A soft glow in the part's colour and a thin halo ring behind the organ. */}
          <div aria-hidden className="pointer-events-none absolute top-1/2 left-1/2 aspect-square h-[78%] -translate-1/2 rounded-full opacity-20 blur-3xl" style={{ background: part.color }} />
          <div
            aria-hidden
            className="pointer-events-none absolute top-1/2 left-1/2 aspect-square h-[86%] -translate-1/2 rotate-[25deg] rounded-full border-[3px] border-mist/45 opacity-80"
            style={{ borderTopColor: part.color, borderRightColor: part.color }}
          />
          <div
            className="absolute inset-x-0 top-0 bottom-12"
            data-model-status={show3d ? (models.data?.[part.model] ? (viewer.status ?? "loading") : "missing") : "ready"}
            role={show3d ? "img" : "region"}
            aria-label={
              show3d
                ? `3D model of the human ${part.label.toLowerCase()} (illustration, not your anatomy). Drag to rotate, or use the view controls.`
                : `Anatomical diagram of the human ${part.label.toLowerCase()} (illustration, not your anatomy).`
            }
          >
            {show3d && models.data ? (
              <OrganScene
                key={viewer.attempt}
                part={part}
                hasModel={!!models.data[part.model]}
                quality={quality}
                background="transparent"
                fill={1.25}
                command={viewer.command}
                resetToken={viewer.resetToken}
                reducedMotion={reduced}
                onStatus={viewer.setStatus}
              />
            ) : (
              <AnatomyDiagram mode="organ" part={part} className="p-2 sm:p-4" />
            )}
          </div>
          {gpu && gpu !== "none" && (
            <div className="absolute inset-x-0 bottom-0 flex flex-wrap items-center justify-center gap-2">
              <div role="group" aria-label="Display mode" className={cn("flex gap-0.5 border p-1 shadow-card", GLASS, "rounded-full")}>
                <button
                  type="button"
                  aria-pressed={viewMode === "diagram"}
                  onClick={() => setViewMode("diagram")}
                  className={cn("inline-flex h-8 items-center gap-1 rounded-full px-3 text-xs transition-colors", viewMode === "diagram" ? "bg-fg font-medium text-bg" : "text-muted hover:text-fg")}
                >
                  <Sparkles className="size-3.5" aria-hidden /> Diagram
                </button>
                <button
                  type="button"
                  aria-pressed={viewMode === "3d"}
                  onClick={() => setViewMode("3d")}
                  className={cn("inline-flex h-8 items-center gap-1 rounded-full px-3 text-xs transition-colors", viewMode === "3d" ? "bg-fg font-medium text-bg" : "text-muted hover:text-fg")}
                >
                  <Box className="size-3.5" aria-hidden /> 3D model
                </button>
              </div>
              {show3d && models.data?.[part.model] && <ModelStatusNote status={viewer.status} subject={`the ${part.label.toLowerCase()}`} onRetry={viewer.retry} />}
              {show3d && <ViewerToolbar subject={`the ${part.label.toLowerCase()}`} onCommand={viewer.send} onReset={viewer.reset} />}
              {show3d && models.data && !models.data[part.model] && (
                <p className="w-full text-center text-[11px] text-muted">
                  Simplified shape: <code className="font-mono">public/models/{part.model}</code> is missing.
                </p>
              )}
            </div>
          )}
          {headline?.latest && (
            <motion.div
              initial={reduced ? false : { opacity: 0, y: 10 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ type: "spring", stiffness: 220, damping: 24, delay: 0.2 }}
              className="glass absolute top-4 right-2 w-44 p-3 text-center sm:right-8"
            >
              {/* Counted measurements (steps, active minutes, sleep) show the latest day's total, as elsewhere on the
                  page, not the last single record. */}
              {(() => {
                const daily = headline.metric.aggregation === "sum" ? latestDailyTotal(headline) : null;
                return (
                  <>
                    <p className="text-xs text-muted">
                      {headline.metric.label}
                      {daily && <span className="block text-[10px]">{daily.when}</span>}
                    </p>
                    <p className="type-metric text-2xl">
                      {formatValue(daily ? daily.value : headline.latest.value, headline.metric)} <span className="font-sans text-xs text-muted">{headline.metric.unit}</span>
                    </p>
                  </>
                );
              })()}
              {headline.latest.source === "simulated" && <p className="text-[10px] font-medium text-warn">Simulated demo data</p>}
            </motion.div>
          )}
        </div>

        <div className="min-w-0">
          <h1 id="organ-title" className="type-display text-5xl sm:text-7xl">
            {part.label}
          </h1>
          <p className="mt-4 max-w-md text-muted">{part.summary}</p>
          <dl className="mt-6 flex flex-wrap gap-x-10 gap-y-4">
            {metrics.length === 0 ? (
              <div>
                <dt className="text-xs text-muted">Measurements</dt>
                <dd className="mt-1 text-lg font-medium">No data available yet</dd>
              </div>
            ) : (
              metrics.map((t) => {
                const item = byType.get(t);
                const dia = t === "systolic_bp" ? byType.get("diastolic_bp") : undefined;
                const value = !item?.latest
                  ? "—"
                  : t === "systolic_bp" && dia?.latest
                    ? `${formatValue(item.latest.value, item.metric)}/${formatValue(dia.latest.value, dia.metric)}`
                    : item.metric.aggregation === "sum"
                      ? formatValue([...item.sparkline].reverse().find((v) => v !== null) ?? null, item.metric)
                      : formatValue(item.latest.value, item.metric);
                return (
                  <div key={t}>
                    <dd className="type-metric text-4xl">
                      {value} <span className="font-sans text-sm text-muted">{item?.metric.unit}</span>
                    </dd>
                    <dt className="mt-0.5 text-xs text-muted">{t === "systolic_bp" ? "Blood pressure" : (item?.metric.label ?? t)}</dt>
                  </div>
                );
              })
            )}
          </dl>
          {overview.data?.includes_simulated && metrics.length > 0 && (
            <p className="mt-4 text-xs text-muted"><Badge tone="warn">Simulated demo data</Badge> Some values are simulated, not real measurements.</p>
          )}
          <nav aria-label="Other body parts" className="mt-6 flex flex-wrap gap-2">
            {PARTS.filter((p) => p.id !== part.id).map((p) => (
              <Link key={p.id} href={`/body/${p.id}`} className="inline-flex items-center gap-1.5 rounded-full border border-line bg-bg px-3 py-1 text-xs hover:bg-surface">
                <span aria-hidden className="size-1.5 rounded-full" style={{ background: p.color }} />
                {p.label}
              </Link>
            ))}
          </nav>
        </div>
      </section>

      <About part={part} byType={byType} loading={overview.isLoading} />

      <Trends part={part} />

      <div className="grid gap-6 xl:grid-cols-[minmax(0,1.5fr)_minmax(0,1fr)]">
        <Readings part={part} />
        <div className="grid content-start gap-6">
          <Reports part={part} />
          <Performance part={part} />
        </div>
      </div>

      <p className="text-xs text-muted">
        Informational only. Not a medical diagnosis. {ANATOMY_NOTE} <AnatomyCredit />
      </p>
    </div>
  );
}

/** What the linked measurements are (general information, never a finding) and which of them have data. */
function About({ part, byType, loading }: { part: BodyPart; byType: Map<string, OverviewItem>; loading: boolean }) {
  return (
    <Panel title={`About these readings`} description="General information. It does not describe your health and is not a diagnosis.">
      <div className="grid gap-6 lg:grid-cols-[minmax(0,1.2fr)_minmax(0,1fr)]">
        <p className="max-w-prose text-sm leading-relaxed">{part.about}</p>
        <div>
          <h3 className="type-label mb-2 font-medium">Data availability</h3>
          {part.metrics.length === 0 ? (
            <p className="rounded-xl bg-surface px-4 py-3 text-sm font-medium">No data available yet</p>
          ) : loading ? (
            <Skeleton className="h-20" />
          ) : (
            <ul className="divide-y divide-line text-sm">
              {part.metrics.map((t) => {
                const item = byType.get(t);
                return (
                  <li key={t} className="flex flex-wrap items-center justify-between gap-2 py-2">
                    <span>{item?.metric.label ?? t}</span>
                    {item?.latest ? (
                      <span className="flex items-center gap-2 text-xs text-muted">
                        Last reading {formatDateTime(item.latest.measured_at)}
                        <SourceBadge source={item.latest.source} />
                      </span>
                    ) : (
                      <span className="text-xs text-muted">No readings yet</span>
                    )}
                  </li>
                );
              })}
            </ul>
          )}
        </div>
      </div>
    </Panel>
  );
}

function Trends({ part }: { part: BodyPart }) {
  const metrics = part.metrics.filter((m) => m !== "diastolic_bp");
  const [days, setDays] = useState<number>(30);
  const [view, setView] = useState<"chart" | "table">("chart");
  const trends = useQueries({
    queries: metrics.map((metric) => ({
      queryKey: ["trend", null, metric, days],
      queryFn: () => healthService.trend({ patientId: null, metric, days }),
    })),
  });
  return (
    <Panel
      title={`${part.label} trends`}
      description="Daily values from your readings. Dashed lines are your highlight thresholds, not medical limits."
      actions={
        metrics.length > 0 && (
          <div className="flex flex-wrap gap-2">
            <div role="radiogroup" aria-label="Date range" className="flex rounded-full bg-surface p-1">
              {RANGES.map((d) => (
                <button key={d} type="button" role="radio" aria-checked={days === d} onClick={() => setDays(d)} className={cn("h-7 rounded-full px-3 text-xs", days === d ? "bg-bg font-medium shadow-card" : "text-muted")}>
                  {d} days
                </button>
              ))}
            </div>
            <div role="group" aria-label="Display as" className="flex rounded-full bg-surface p-1">
              {(["chart", "table"] as const).map((v) => (
                <button key={v} type="button" aria-pressed={view === v} onClick={() => setView(v)} className={cn("h-7 rounded-full px-3 text-xs capitalize", view === v ? "bg-bg font-medium shadow-card" : "text-muted")}>
                  {v}
                </button>
              ))}
            </div>
          </div>
        )
      }
    >
      {metrics.length === 0 ? (
        <EmptyState title="No data available yet">HealthMax does not record measurements for this part.</EmptyState>
      ) : (
        <div className={cn("grid gap-6", metrics.length > 1 && "lg:grid-cols-2")}>
          {trends.map((q, i) => (
            <div key={metrics[i]} className="min-w-0">
              {q.error ? (
                <ErrorState title="This trend could not be loaded" />
              ) : !q.data ? (
                <Skeleton className="h-64" />
              ) : (
                <>
                  <p className="mb-2 flex flex-wrap items-baseline gap-x-3 text-sm">
                    <span className="font-medium">{q.data.metric.label}</span>
                    {q.data.summary.count > 0 && (
                      <span className="text-muted">
                        average {formatValue(q.data.summary.mean, q.data.metric)} {q.data.metric.unit}
                        {q.data.change_percent !== null && ` (${q.data.change_percent > 0 ? "+" : ""}${q.data.change_percent}% vs previous ${days} days)`}
                      </span>
                    )}
                    {q.data.includes_simulated && <Badge tone="warn">Simulated demo data</Badge>}
                  </p>
                  {q.data.summary.count === 0 ? (
                    <EmptyState title="No data available yet">No readings in this period.</EmptyState>
                  ) : view === "chart" ? (
                    <TrendChart trend={q.data} height="h-56" />
                  ) : (
                    <TrendTable trend={q.data} />
                  )}
                </>
              )}
            </div>
          ))}
        </div>
      )}
    </Panel>
  );
}

function statusOf(m: Measurement, thresholds: Threshold[] | undefined): { label: string; tone: "ok" | "warn" | "danger" | "neutral" } {
  const t = thresholds?.find((x) => x.metric_type === m.metric_type);
  if (!t || (t.low === null && t.high === null)) return { label: "No threshold", tone: "neutral" };
  if (t.low !== null && m.value < t.low) return { label: "Low", tone: "warn" };
  if (t.high !== null && m.value > t.high) return { label: "High", tone: "danger" };
  return { label: "Normal", tone: "ok" };
}

function Readings({ part }: { part: BodyPart }) {
  const metrics: MetricType[] = part.metrics;
  const lists = useQueries({
    queries: metrics.map((metric) => ({
      queryKey: ["measurements", null, metric, "organ"],
      queryFn: () => healthService.measurements({ patientId: null, metric, page: 1, pageSize: 8 }),
    })),
  });
  const thresholds = useQuery({ queryKey: ["thresholds", null], queryFn: () => healthService.thresholds(null) });
  const metricsInfo = useQuery({ queryKey: ["metrics"], queryFn: healthService.metrics, staleTime: Infinity });
  const rows = lists
    .flatMap((q) => q.data?.items ?? [])
    .sort((a, b) => b.measured_at.localeCompare(a.measured_at))
    .slice(0, 10);
  const loading = lists.some((q) => q.isLoading);
  return (
    <Panel title="Recent readings" description="Status compares each value with your highlight thresholds. It is informational, not a clinical judgement.">
      {metrics.length === 0 ? (
        <EmptyState title="No data available yet">HealthMax does not record measurements for this part.</EmptyState>
      ) : loading ? (
        <Skeleton className="h-48" />
      ) : rows.length === 0 ? (
        <EmptyState title="No data available yet">Add readings in Health monitoring.</EmptyState>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm tabular-nums">
            <caption className="sr-only">Recent {part.label.toLowerCase()} readings</caption>
            <thead className="text-xs text-muted">
              <tr className="border-b border-line">
                <th scope="col" className="py-2 pr-4 font-medium">Date and time</th>
                <th scope="col" className="py-2 pr-4 font-medium">Measurement</th>
                <th scope="col" className="py-2 pr-4 text-right font-medium">Value</th>
                <th scope="col" className="py-2 pr-4 font-medium">Source</th>
                <th scope="col" className="py-2 font-medium">Status</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-line">
              {rows.map((m) => {
                const info = metricsInfo.data?.find((x) => x.type === m.metric_type);
                const s = statusOf(m, thresholds.data);
                return (
                  <tr key={m.id}>
                    <td className="py-2.5 pr-4 whitespace-nowrap">{formatDateTime(m.measured_at)}</td>
                    <td className="py-2.5 pr-4">{info?.label ?? m.metric_type}</td>
                    <td className="py-2.5 pr-4 text-right whitespace-nowrap">
                      {info ? formatValue(m.value, info) : m.value} <span className="text-muted">{m.unit}</span>
                    </td>
                    <td className="py-2.5 pr-4">{m.source === "simulated" ? <Badge tone="warn">Simulated demo data</Badge> : <span className="text-muted">{SOURCE_SHORT[m.source]}</span>}</td>
                    <td className="py-2.5"><Badge tone={s.tone}>{s.label}</Badge></td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
      {metrics.length > 0 && (
        <Link href={`/monitoring?metric=${metrics[0]}#readings`} className="mt-3 inline-block text-sm font-medium text-trace hover:underline">
          See all readings
        </Link>
      )}
    </Panel>
  );
}

function Reports({ part }: { part: BodyPart }) {
  const types = REPORT_TYPES[part.id];
  const q = useQuery({ queryKey: ["agent-reports", "organ"], queryFn: () => agentService.reports(null), enabled: types.length > 0 });
  const items = (q.data?.items ?? []).filter((r) => types.includes(r.report_type)).slice(0, 5);
  return (
    <Panel title="Reports" description={types.length ? "Generated reports that include this part's readings." : undefined}>
      {types.length === 0 ? (
        <EmptyState title="No data available yet">No HealthMax report covers this part.</EmptyState>
      ) : q.isLoading ? (
        <Skeleton className="h-24" />
      ) : items.length === 0 ? (
        <EmptyState title="No reports yet">
          <Link href="/reports" className="text-trace underline underline-offset-2 hover:no-underline">Generate a report</Link>
        </EmptyState>
      ) : (
        <ul className="divide-y divide-line text-sm">
          {items.map((r) => (
            <li key={r.id} className="flex items-center gap-3 py-2.5">
              <ClipboardList className="size-4 shrink-0 text-muted" aria-hidden />
              <Link href={`/reports?report=${r.id}`} className="min-w-0 flex-1 truncate font-medium hover:underline">{r.title}</Link>
              <Badge tone="neutral">{REPORT_LABEL[r.report_type]}</Badge>
              <span className="shrink-0 text-xs text-muted">{formatDate(r.created_at)}</span>
            </li>
          ))}
        </ul>
      )}
    </Panel>
  );
}

function Performance({ part }: { part: BodyPart }) {
  const wanted = MODELS[part.id];
  const q = useQuery({ queryKey: ["ml-evaluations"], queryFn: mlService.evaluations, enabled: wanted.length > 0, staleTime: 5 * 60_000 });
  return (
    <Panel title="Model performance" description={wanted.length ? "How the analysis models behind this part scored on held-out test data. Not clinical validation." : undefined}>
      {wanted.length === 0 ? (
        <EmptyState title="No data available yet">No HealthMax model analyses this part.</EmptyState>
      ) : q.isLoading ? (
        <Skeleton className="h-24" />
      ) : q.error || !q.data ? (
        <ErrorState title="Model results could not be loaded" />
      ) : (
        <ul className="grid gap-3 text-sm">
          {wanted.map((id) => (
            <ModelRow key={id} id={id} ev={q.data} />
          ))}
        </ul>
      )}
      {wanted.length > 0 && (
        <Link href="/models/evaluation" className="mt-3 inline-block text-sm font-medium text-trace hover:underline">
          Full model evaluation
        </Link>
      )}
    </Panel>
  );
}

function ModelRow({ id, ev }: { id: "anomaly" | "har" | "fall"; ev: Evaluations }) {
  const title = { anomaly: "Unusual-change detection", har: "Activity recognition", fall: "Fall-like event detection" }[id];
  const e = ev[id];
  if (!e.available) {
    return (
      <li className="rounded-xl bg-surface p-3">
        <p className="font-medium">{title}</p>
        <p className="text-xs text-muted">Not available: {e.reason}</p>
      </li>
    );
  }
  let stats: { label: string; value: string }[] = [];
  let note = "";
  if (id === "anomaly" && "results" in e) {
    const best = Object.entries(e.results).sort((a, b) => b[1].day_f1 - a[1].day_f1)[0];
    if (best) {
      stats = [
        { label: "Day F1", value: pct(best[1].day_f1) },
        { label: "Episodes found", value: pct(best[1].episode_detection_rate) },
        { label: "False alarms / 30 days", value: best[1].false_alarms_per_30_normal_days.toFixed(1) },
      ];
      note = `${best[0]} method; ${e.dataset.synthetic ? "synthetic test data" : e.dataset.name}.`;
    }
  } else if ("comparison" in e) {
    const row = e.comparison.find((r) => r.model === e.served) ?? e.comparison[0];
    if (row && id === "har") {
      stats = [
        { label: "Accuracy", value: pct(row.test.accuracy) },
        { label: "Macro F1", value: pct(row.test.macro_f1) },
      ];
      note = `${row.model}, tested on people not seen in training.`;
    } else if (row) {
      stats = [
        { label: "Sensitivity", value: pct(row.test.recall_sensitivity) },
        { label: "Specificity", value: pct(row.test.specificity) },
        { label: "False alarms / hour", value: row.stream?.false_alarms_per_hour?.toFixed(2) ?? "—" },
      ];
      note = `${row.model}; experimental, every event needs human review.`;
    }
  }
  return (
    <li className="rounded-xl bg-surface p-3">
      <p className="flex items-center gap-1.5 font-medium">
        <Gauge className="size-3.5 text-muted" aria-hidden /> {title}
        <span className="ml-auto text-xs font-normal text-muted">v{e.version}</span>
      </p>
      <dl className="mt-2 flex flex-wrap gap-x-6 gap-y-1">
        {stats.map((s) => (
          <div key={s.label}>
            <dt className="text-[11px] text-muted">{s.label}</dt>
            <dd className="font-display text-lg font-semibold tabular-nums">{s.value}</dd>
          </div>
        ))}
      </dl>
      {note && <p className="mt-1 text-xs text-muted">{note}</p>}
    </li>
  );
}

/** Index of all parts with their headline reading. */
export function BodyIndex() {
  const { byType } = useBodyData();
  return (
    <ul className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
      {PARTS.map((p) => {
        const first = p.metrics[0] ? byType.get(p.metrics[0]) : undefined;
        return (
          <li key={p.id}>
            <Link href={`/body/${p.id}`} className="group flex h-full flex-col rounded-3xl border border-line bg-bg/90 p-5 shadow-card transition-all hover:-translate-y-0.5 hover:bg-surface">
              <div className="flex items-center justify-between gap-2">
                <span className="flex items-center gap-2 text-xs text-muted">
                  <span aria-hidden className="size-2 rounded-full" style={{ background: p.color }} />
                  {p.metrics.length ? `${p.metrics.filter((m) => m !== "diastolic_bp").length} measurement${p.metrics.length > 1 ? "s" : ""}` : "No data available yet"}
                </span>
                <Image src={p.image} alt="" aria-hidden width={48} height={48} className="size-12 object-contain transition-transform duration-300 group-hover:scale-110" />
              </div>
              <span className="mt-4 font-display text-3xl font-semibold tracking-tight">{p.label}</span>
              {first?.latest ? (
                <span className="mt-2 flex items-end justify-between gap-2">
                  <span className="text-sm">
                    {first.metric.label}: {formatValue(first.metric.aggregation === "sum" ? ([...first.sparkline].reverse().find((v) => v !== null) ?? null) : first.latest.value, first.metric)} {first.metric.unit}
                    {first.latest.source === "simulated" && <span className="block text-[11px] text-warn">Simulated demo data</span>}
                  </span>
                  <Sparkline values={first.sparkline} width={72} height={24} accent={p.id === "heart"} />
                </span>
              ) : (
                <span className="mt-2 text-sm text-muted">{p.metrics.length ? "No readings yet" : "Not measured by HealthMax"}</span>
              )}
            </Link>
          </li>
        );
      })}
    </ul>
  );
}
