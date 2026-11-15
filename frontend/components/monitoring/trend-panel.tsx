"use client";

import { useState } from "react";
import { TrendChart, TrendTable } from "@/components/charts/trend-chart";
import { Button } from "@/components/ui/button";
import { Badge, EmptyState, Panel } from "@/components/ui/panel";
import { formatValue, SOURCE_SHORT } from "@/lib/metrics";
import { cn, formatDateTime } from "@/lib/utils";
import type { MeasurementSource, TrendResponse } from "@/types/health";

function Stat({ label, value, hint }: { label: string; value: string; hint?: string }) {
  return (
    <div>
      <dt className="text-xs text-muted">{label}</dt>
      <dd className="mt-0.5 font-display text-2xl font-light tracking-tight tabular-nums">{value}</dd>
      {hint && <dd className="text-xs text-muted">{hint}</dd>}
    </div>
  );
}

export function TrendPanel({ trend, days, refetching }: { trend: TrendResponse; days: number; refetching: boolean }) {
  const [view, setView] = useState<"chart" | "table">("chart");
  const m = trend.metric;
  const s = trend.summary;
  const isSum = m.aggregation === "sum";
  const outside = trend.readings_below_low + trend.readings_above_high;
  const change = trend.change_percent;
  const sources = Object.entries(trend.source_counts) as [MeasurementSource, number][];

  return (
    <Panel
      title={`${m.label}, ${isSum ? "daily total" : "daily average"}`}
      description={[
        `${days === 365 ? "Past year" : `Past ${days} days`}, days in ${trend.timezone}.`,
        isSum ? "" : "Shaded band: lowest to highest reading that day.",
      ].join(" ")}
      actions={
        <div className="flex gap-1" role="group" aria-label="Display as">
          <Button size="sm" variant={view === "chart" ? "secondary" : "ghost"} aria-pressed={view === "chart"} onClick={() => setView("chart")}>
            Chart
          </Button>
          <Button size="sm" variant={view === "table" ? "secondary" : "ghost"} aria-pressed={view === "table"} onClick={() => setView("table")}>
            Table
          </Button>
        </div>
      }
    >
      {trend.includes_simulated && (
        <p className="mb-4 flex items-start gap-2 rounded-xl border border-warn/30 bg-warn/8 px-3 py-2 text-sm">
          <Badge tone="warn">Simulated</Badge>
          <span>This period includes simulated demonstration data. Those values do not describe a real person.</span>
        </p>
      )}

      {s.count === 0 ? (
        <EmptyState title={`No ${m.label.toLowerCase()} readings in this period`}>
          Add a reading, import a CSV file, or choose a longer period.
        </EmptyState>
      ) : (
        <div className={cn("transition-opacity", refetching && "opacity-60")}>
          <dl className="mb-5 grid grid-cols-2 gap-x-6 gap-y-4 sm:grid-cols-3 lg:grid-cols-5">
            <Stat
              label={isSum ? "Average per day" : "Average"}
              value={`${formatValue(s.mean, m)} ${m.unit}`}
              hint={`${s.days_with_data} of ${trend.daily.length} days with data`}
            />
            <Stat label={isSum ? "Lowest day" : "Lowest reading"} value={`${formatValue(s.min, m)} ${m.unit}`} />
            <Stat label={isSum ? "Highest day" : "Highest reading"} value={`${formatValue(s.max, m)} ${m.unit}`} />
            <Stat
              label={`Change vs previous ${days} days`}
              value={change === null ? "—" : `${change > 0 ? "+" : ""}${change}%`}
              hint={trend.previous_period_mean === null ? "No earlier data to compare" : `Was ${formatValue(trend.previous_period_mean, m)} ${m.unit}`}
            />
            <Stat
              label="Outside your thresholds"
              value={String(outside)}
              hint={
                trend.thresholds.low === null && trend.thresholds.high === null
                  ? "No thresholds set"
                  : `${trend.readings_below_low} low, ${trend.readings_above_high} high`
              }
            />
          </dl>

          {view === "chart" ? <TrendChart trend={trend} /> : <TrendTable trend={trend} />}

          <div className="mt-4 flex flex-wrap items-center gap-x-4 gap-y-2 border-t border-line pt-3 text-xs text-muted">
            <span>
              Data sources:{" "}
              {sources.map(([src, n], i) => (
                <span key={src}>
                  {i > 0 && ", "}
                  {SOURCE_SHORT[src]} {n.toLocaleString()}
                </span>
              ))}
            </span>
            {trend.latest && (
              <span>
                Latest: {formatValue(trend.latest.value, m)} {m.unit} on {formatDateTime(trend.latest.measured_at)} (
                {trend.latest.source_label.toLowerCase()})
              </span>
            )}
          </div>
        </div>
      )}
      <p className="mt-3 text-xs text-muted">{trend.notice}</p>
    </Panel>
  );
}
