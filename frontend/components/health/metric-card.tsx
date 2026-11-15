import { Activity, Droplet, Footprints, HeartPulse, Moon, Scale, Thermometer, Wind } from "lucide-react";
import { Sparkline } from "@/components/charts/sparkline";
import { HealthStatusIndicator, SourceBadge } from "@/components/health/source-badge";
import { formatValue } from "@/lib/metrics";
import { cn, formatDateTime } from "@/lib/utils";
import type { MetricType, OverviewItem } from "@/types/health";

export const METRIC_ICON: Partial<Record<MetricType, React.ComponentType<{ className?: string }>>> = {
  heart_rate: HeartPulse,
  systolic_bp: Activity,
  spo2: Droplet,
  body_temperature: Thermometer,
  respiratory_rate: Wind,
  sleep_duration: Moon,
  weight: Scale,
  steps: Footprints,
};

const dayLabel = new Intl.DateTimeFormat(undefined, { weekday: "long" });

/** For cumulative metrics (steps, sleep) the card shows the latest day's total, not the last individual record. */
export function latestDailyTotal(item: OverviewItem): { value: number; when: string; index: number } | null {
  const idx = item.sparkline.findLastIndex((v) => v !== null);
  if (idx < 0) return null;
  const daysAgo = item.sparkline.length - 1 - idx;
  const when = daysAgo === 0 ? "Today so far" : daysAgo === 1 ? "Yesterday" : dayLabel.format(new Date(Date.now() - daysAgo * 86_400_000));
  return { value: item.sparkline[idx] as number, when, index: idx };
}

/** Comparison with the previous days of the 7-day window (mean of the other days). Null when there is nothing to compare. */
export function comparison(item: OverviewItem): { delta: number; basis: string } | null {
  const m = item.metric;
  if (m.aggregation === "sum") {
    const daily = latestDailyTotal(item);
    if (!daily) return null;
    const others = item.sparkline.filter((v, i): v is number => v !== null && i !== daily.index);
    if (others.length === 0) return null;
    const mean = others.reduce((a, b) => a + b, 0) / others.length;
    return { delta: daily.value - mean, basis: "vs earlier days this week" };
  }
  if (!item.latest || item.seven_day_mean === null) return null;
  return { delta: item.latest.value - item.seven_day_mean, basis: "vs 7-day average" };
}

function Delta({ item }: { item: OverviewItem }) {
  const c = comparison(item);
  if (!c) return <span className="text-xs text-muted">No earlier readings to compare</span>;
  const m = item.metric;
  const rounded = Number(c.delta.toFixed(m.decimals));
  const sign = rounded > 0 ? "+" : rounded < 0 ? "−" : "±";
  return (
    <span className="text-xs text-muted">
      <span className="font-medium text-fg tabular-nums">
        {sign}
        {formatValue(Math.abs(rounded), m)}
      </span>{" "}
      {c.basis}
    </span>
  );
}

/**
 * One measurement: latest value with unit, comparison, 7-day sparkline, timestamp and provenance.
 * Heart rate gets the red accent mark; everything else stays neutral.
 */
export function MetricCard({ item, diastolic, className }: { item: OverviewItem; diastolic?: OverviewItem; className?: string }) {
  const m = item.metric;
  const label = m.type === "systolic_bp" ? "Blood pressure" : m.label;
  const Icon = METRIC_ICON[m.type] ?? Activity;
  const daily = m.aggregation === "sum" ? latestDailyTotal(item) : null;
  const value = daily
    ? formatValue(daily.value, m)
    : m.type === "systolic_bp" && diastolic?.latest && item.latest
      ? `${formatValue(item.latest.value, m)}/${formatValue(diastolic.latest.value, diastolic.metric)}`
      : formatValue(item.latest?.value, m);
  const accent = m.type === "heart_rate";
  return (
    <article className={cn("flex min-w-0 flex-col rounded-2xl border border-line bg-bg p-4 shadow-card sm:p-5", className)} aria-label={label}>
      <div className="flex items-start justify-between gap-2">
        <p className="flex items-center gap-2 text-sm text-muted">
          <span className={cn("inline-flex size-7 items-center justify-center rounded-full", accent ? "bg-accent-soft text-accent" : "bg-surface text-fg")}>
            <Icon className="size-3.5" aria-hidden />
          </span>
          {label}
        </p>
        {item.latest && <SourceBadge source={item.latest.source} />}
      </div>
      {item.latest ? (
        <>
          <p className="mt-3 font-display text-3xl font-light tracking-tight tabular-nums">
            {value} <span className="font-sans text-sm font-normal text-muted">{m.unit}</span>
          </p>
          <div className="mt-1 min-h-4">
            {item.out_of_range_latest ? <HealthStatusIndicator outOfRange /> : <Delta item={item} />}
          </div>
          <div className="mt-auto flex items-end justify-between gap-2 pt-3">
            <p className="text-xs text-muted">{daily ? daily.when : formatDateTime(item.latest.measured_at)}</p>
            <Sparkline values={item.sparkline} width={96} height={30} accent={accent} />
          </div>
        </>
      ) : (
        <p className="mt-3 text-sm text-muted">No readings yet</p>
      )}
    </article>
  );
}
