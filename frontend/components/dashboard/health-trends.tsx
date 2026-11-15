"use client";

import { keepPreviousData, useQuery } from "@tanstack/react-query";
import dynamic from "next/dynamic";
import Link from "next/link";
import { useState } from "react";
import { Badge, EmptyState, ErrorState, Panel, Skeleton } from "@/components/ui/panel";
import { formatValue } from "@/lib/metrics";
import { cn } from "@/lib/utils";
import { healthService } from "@/services/health";
import type { MetricType } from "@/types/health";

// Recharts is the heaviest module on the dashboard; load it only when this card renders.
const TrendChart = dynamic(() => import("@/components/charts/trend-chart").then((m) => m.TrendChart), {
  ssr: false,
  loading: () => <Skeleton className="h-64" />,
});

const CHOICES: { type: MetricType; label: string }[] = [
  { type: "heart_rate", label: "Heart rate" },
  { type: "systolic_bp", label: "Blood pressure" },
  { type: "spo2", label: "Blood oxygen" },
  { type: "body_temperature", label: "Temperature" },
  { type: "respiratory_rate", label: "Breathing" },
  { type: "sleep_duration", label: "Sleep" },
  { type: "weight", label: "Weight" },
];
const RANGES = [7, 30, 90] as const;

/** Segmented control (radio group) shared by the measurement and range pickers. */
function Segmented<T extends string | number>({
  label,
  options,
  value,
  onChange,
}: {
  label: string;
  options: { value: T; label: string }[];
  value: T;
  onChange: (v: T) => void;
}) {
  return (
    <div role="radiogroup" aria-label={label} className="flex max-w-full gap-0.5 overflow-x-auto rounded-full bg-surface p-1">
      {options.map((o) => (
        <button
          key={String(o.value)}
          type="button"
          role="radio"
          aria-checked={value === o.value}
          onClick={() => onChange(o.value)}
          className={cn(
            "h-7 shrink-0 rounded-full px-3 text-xs whitespace-nowrap transition-colors",
            value === o.value ? "bg-bg font-medium text-fg shadow-card" : "text-muted hover:text-fg",
          )}
        >
          {o.label}
        </button>
      ))}
    </div>
  );
}

export function HealthTrends() {
  const [metric, setMetric] = useState<MetricType>("heart_rate");
  const [days, setDays] = useState<number>(30);
  const trend = useQuery({
    queryKey: ["trend", null, metric, days],
    queryFn: () => healthService.trend({ patientId: null, metric, days }),
    placeholderData: keepPreviousData,
  });
  const t = trend.data;
  const m = t?.metric;
  const change = t?.change_percent ?? null;

  return (
    <Panel
      title="Health trends"
      description="Daily values for the period you choose. Open monitoring for the full history."
      actions={
        <Link href={`/monitoring?metric=${metric}`} className="text-sm font-medium text-trace hover:underline">
          Open in monitoring
        </Link>
      }
    >
      <div className="flex flex-wrap items-center justify-between gap-3">
        <Segmented label="Measurement" options={CHOICES.map((c) => ({ value: c.type, label: c.label }))} value={metric} onChange={setMetric} />
        <Segmented label="Date range" options={RANGES.map((d) => ({ value: d, label: `${d} days` }))} value={days} onChange={setDays} />
      </div>

      {trend.error && <div className="mt-4"><ErrorState title="The trend could not be loaded">Refresh the page to try again.</ErrorState></div>}
      {!t && !trend.error && <Skeleton className="mt-4 h-72" />}
      {t && m && (
        <div className={cn("mt-4 transition-opacity", trend.isFetching && trend.isPlaceholderData && "opacity-60")}>
          {t.summary.count === 0 ? (
            <EmptyState title={`No ${m.label.toLowerCase()} readings in the past ${days} days`}>Add readings in Health monitoring.</EmptyState>
          ) : (
            <>
              <dl className="mb-3 flex flex-wrap items-end gap-x-8 gap-y-2">
                <div>
                  <dt className="text-xs text-muted">{m.aggregation === "sum" ? "Average per day" : "Average"}</dt>
                  <dd className="font-display text-3xl font-light tracking-tight tabular-nums">
                    {formatValue(t.summary.mean, m)} <span className="font-sans text-sm text-muted">{m.unit}</span>
                  </dd>
                </div>
                <div>
                  <dt className="text-xs text-muted">Previous {days} days</dt>
                  <dd className="text-sm">
                    {t.previous_period_mean === null ? (
                      <span className="text-muted">No earlier data to compare</span>
                    ) : (
                      <>
                        {formatValue(t.previous_period_mean, m)} {m.unit}
                        {change !== null && (
                          <span className="ml-1.5 text-muted">({change > 0 ? "+" : ""}{change}%)</span>
                        )}
                      </>
                    )}
                  </dd>
                </div>
                {t.includes_simulated && <Badge tone="warn">Includes simulated data</Badge>}
              </dl>
              <TrendChart trend={t} height="h-64" />
            </>
          )}
        </div>
      )}
    </Panel>
  );
}
