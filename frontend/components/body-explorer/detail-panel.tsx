"use client";

import { AlertTriangle, ArrowUpRight, Box } from "lucide-react";
import Link from "next/link";
import { Sparkline } from "@/components/charts/sparkline";
import { METRIC_ICON } from "@/components/health/metric-card";
import { Skeleton } from "@/components/ui/panel";
import { formatValue } from "@/lib/metrics";
import { cn, formatDate, formatDateTime } from "@/lib/utils";
import type { AnomalyRunSummary } from "@/types/ml";
import type { MeasurementSource, MetricType, OverviewItem } from "@/types/health";
import { PARTS, type BodyPart, type PartId } from "./parts";

export interface Insights {
  anomaly: AnomalyRunSummary | null;
  pendingFalls: number;
}

const SOURCE_TEXT: Record<MeasurementSource, string> = {
  device: "Measured",
  manual: "Entered by hand",
  simulated: "Simulated demo data",
  model_estimate: "Model estimate",
};

/** Provenance label; simulated and estimated values are always called out in words. */
function SourceTag({ source }: { source: MeasurementSource }) {
  const flagged = source === "simulated" || source === "model_estimate";
  return (
    <span className={cn("inline-flex rounded-full border px-2 py-0.5 text-[11px] font-medium", flagged ? "border-warn/30 bg-warn/10 text-warn" : "border-line bg-surface text-muted")}>
      {SOURCE_TEXT[source]}
    </span>
  );
}

export function valueText(item: OverviewItem, diastolic?: OverviewItem): string {
  const m = item.metric;
  if (m.aggregation === "sum") {
    const last = [...item.sparkline].reverse().find((v) => v !== null);
    return formatValue(last ?? null, m);
  }
  if (m.type === "systolic_bp" && diastolic?.latest && item.latest) {
    return `${formatValue(item.latest.value, m)}/${formatValue(diastolic.latest.value, diastolic.metric)}`;
  }
  return formatValue(item.latest?.value, m);
}

export const LABEL: Partial<Record<MetricType, string>> = { systolic_bp: "Blood pressure", steps: "Activity (steps)", sleep_duration: "Sleep" };

/** Frosted-glass card floating over the 3D view. */
export function MetricGlassCard({ type, item, diastolic }: { type: MetricType; item?: OverviewItem; diastolic?: OverviewItem }) {
  const Icon = METRIC_ICON[type];
  const label = LABEL[type] ?? item?.metric.label ?? type;
  return (
    <div className="rounded-2xl border border-white/60 bg-white/55 p-4 shadow-card backdrop-blur-xl dark:border-white/10 dark:bg-white/5">
      <div className="flex items-center justify-between gap-2">
        <p className="flex items-center gap-1.5 text-xs text-muted">
          {Icon && <Icon className="size-3.5" aria-hidden />}
          {label}
        </p>
        {item?.latest && item.latest.source === "simulated" && <span className="text-[10px] font-medium text-warn">Simulated demo data</span>}
      </div>
      {item?.latest ? (
        <>
          <p className="mt-1.5 font-display text-2xl font-semibold tabular-nums">
            {valueText(item, diastolic)} <span className="font-sans text-xs text-muted">{item.metric.unit}</span>
          </p>
          <div className="mt-1 flex items-end justify-between gap-2">
            <span className="text-[11px] text-muted">{formatDateTime(item.latest.measured_at)}</span>
            <Sparkline values={item.sparkline} width={64} height={22} accent={type === "heart_rate"} />
          </div>
        </>
      ) : (
        <p className="mt-1.5 text-sm font-medium">No data available yet</p>
      )}
    </div>
  );
}

function MetricRows({ part, byType }: { part: BodyPart; byType: Map<string, OverviewItem> }) {
  const rows = part.metrics.filter((m) => m !== "diastolic_bp");
  if (rows.length === 0) return <p className="rounded-xl bg-surface px-4 py-3 text-sm font-medium">No data available yet</p>;
  return (
    <dl className="grid gap-2">
      {rows.map((t) => {
        const item = byType.get(t);
        return (
          <div key={t} className="rounded-xl bg-surface px-4 py-3">
            <dt className="flex items-center justify-between gap-2 text-xs text-muted">
              {LABEL[t] ?? item?.metric.label ?? t}
              {item?.latest && <SourceTag source={item.latest.source} />}
            </dt>
            <dd className="mt-1">
              {item?.latest ? (
                <div className="flex items-end justify-between gap-3">
                  <div>
                    <span className="font-display text-2xl font-semibold tabular-nums">{valueText(item, t === "systolic_bp" ? byType.get("diastolic_bp") : undefined)}</span>{" "}
                    <span className="text-xs text-muted">{item.metric.unit}</span>
                    <span className="block text-xs text-muted">
                      {item.metric.aggregation === "sum" ? "Latest day total" : `Latest, ${formatDateTime(item.latest.measured_at)}`}
                    </span>
                    {item.out_of_range_latest && <span className="block text-xs font-medium text-warn">Outside your highlight thresholds</span>}
                  </div>
                  <Sparkline values={item.sparkline} width={80} height={26} accent={t === "heart_rate"} />
                </div>
              ) : (
                <span className="text-sm font-medium">No data available yet</span>
              )}
            </dd>
          </div>
        );
      })}
    </dl>
  );
}

function ExtraRows({ part, insights }: { part: BodyPart; insights?: Insights }) {
  if (!part.extras?.length) return null;
  return (
    <ul className="grid gap-2 text-sm">
      {part.extras.includes("anomaly") && (
        <li className="flex items-start gap-2 rounded-xl border border-line px-4 py-3">
          {insights?.anomaly && insights.anomaly.flagged_days > 0 && <AlertTriangle className="mt-0.5 size-4 shrink-0 text-warn" aria-hidden />}
          <span>
            <span className="block text-xs text-muted">Unusual-change analysis (model output)</span>
            {!insights ? "Loading…" : insights.anomaly ? (
              <>
                {insights.anomaly.flagged_days} unusual {insights.anomaly.flagged_days === 1 ? "day" : "days"} between {formatDate(insights.anomaly.analysis_start)} and {formatDate(insights.anomaly.analysis_end)}.{" "}
                <Link href="/anomalies" className="text-trace underline underline-offset-2 hover:no-underline">View</Link>
              </>
            ) : (
              <>No data available yet. <Link href="/anomalies" className="text-trace underline underline-offset-2 hover:no-underline">Run an analysis</Link></>
            )}
          </span>
        </li>
      )}
      {part.extras.includes("falls") && (
        <li className="flex items-start gap-2 rounded-xl border border-line px-4 py-3">
          {insights && insights.pendingFalls > 0 && <AlertTriangle className="mt-0.5 size-4 shrink-0 text-warn" aria-hidden />}
          <span>
            <span className="block text-xs text-muted">Fall-like events (unconfirmed, need human review)</span>
            {!insights ? "Loading…" : (
              <>
                {insights.pendingFalls} waiting for review. <Link href="/fall-detection" className="text-trace underline underline-offset-2 hover:no-underline">Open</Link>
              </>
            )}
          </span>
        </li>
      )}
    </ul>
  );
}

/** Side panel: the selected part's readings, or a prompt and the part list when nothing is selected. */
export function DetailPanel({
  part,
  byType,
  insights,
  loading,
  onSelect,
  modelFound,
}: {
  part: BodyPart | null;
  byType: Map<string, OverviewItem>;
  insights?: Insights;
  loading: boolean;
  onSelect: (id: PartId) => void;
  modelFound?: boolean;
}) {
  return (
    <aside aria-live="polite" aria-label="Selected body part" className="rounded-2xl border border-white/60 bg-white/60 p-5 shadow-card backdrop-blur-xl dark:border-white/10 dark:bg-white/5">
      {!part ? (
        <>
          <p className="text-xs text-muted">Nothing selected</p>
          <h3 className="mt-0.5 text-xl font-normal tracking-tight">Choose a part</h3>
          <p className="mt-1 text-sm text-muted">Select a glowing part in the model or a name below.</p>
          <ul className="mt-4 grid grid-cols-2 gap-2">
            {PARTS.map((p) => (
              <li key={p.id}>
                <button type="button" onClick={() => onSelect(p.id)} className="flex w-full items-center gap-2 rounded-xl border border-line bg-bg px-3 py-2 text-left text-sm hover:bg-surface">
                  <span aria-hidden className="size-2 shrink-0 rounded-full" style={{ background: p.color }} />
                  {p.label}
                </button>
              </li>
            ))}
          </ul>
        </>
      ) : (
        <>
          <p className="text-xs text-muted">Selected</p>
          <h3 className="mt-0.5 flex items-center gap-2 text-2xl font-semibold tracking-tight">
            <span aria-hidden className="size-2.5 rounded-full" style={{ background: part.color }} />
            {part.label}
          </h3>
          <p className="mt-1 text-sm text-muted">{part.summary}</p>
          <div className="mt-4 grid gap-3">
            {loading ? <Skeleton className="h-24" /> : <MetricRows part={part} byType={byType} />}
            <ExtraRows part={part} insights={insights} />
          </div>
          <div className="mt-4 flex flex-wrap gap-x-4 gap-y-2">
            <Link href={`/body/${part.id}`} className="inline-flex items-center gap-1 rounded-full bg-brand px-3.5 py-1.5 text-sm font-medium text-brand-fg hover:opacity-85">
              Open {part.label.toLowerCase()} dashboard <ArrowUpRight className="size-3.5" aria-hidden />
            </Link>
            {part.metrics.length > 0 && (
              <Link href={`/monitoring?metric=${part.metrics[0]}`} className="inline-flex items-center gap-1 text-sm font-medium text-trace hover:underline">
                Readings history <ArrowUpRight className="size-3.5" aria-hidden />
              </Link>
            )}
          </div>
          {modelFound === false && (
            <p className="mt-4 flex items-start gap-1.5 text-xs text-muted">
              <Box className="mt-0.5 size-3.5 shrink-0" aria-hidden />
              <span>Placeholder shape. Add <code className="font-mono break-all">public/models/{part.model}</code> to show a detailed model.</span>
            </p>
          )}
        </>
      )}
      <p className="mt-5 text-xs text-muted">Informational only. Not a medical diagnosis.</p>
    </aside>
  );
}

/** Accessible alternative to the 3D view: every part with its readings, as a list. */
export function PartListView({
  byType,
  insights,
  selected,
  onSelect,
}: {
  byType: Map<string, OverviewItem>;
  insights?: Insights;
  selected: PartId | null;
  onSelect: (id: PartId) => void;
}) {
  return (
    <ul className="grid gap-3 md:grid-cols-2">
      {PARTS.map((p) => (
        <li key={p.id} className={cn("rounded-2xl border bg-bg p-4", selected === p.id ? "border-fg" : "border-line")}>
          <h3 className="flex items-center gap-2 text-base font-medium">
            <span aria-hidden className="size-2 rounded-full" style={{ background: p.color }} />
            <button type="button" onClick={() => onSelect(p.id)} aria-pressed={selected === p.id} className="hover:underline">
              {p.label}
            </button>
          </h3>
          <p className="mt-1 mb-3 text-xs text-muted">{p.summary}</p>
          <div className="grid gap-2">
            <MetricRows part={p} byType={byType} />
            <ExtraRows part={p} insights={insights} />
          </div>
        </li>
      ))}
    </ul>
  );
}
