"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { Sparkline } from "@/components/charts/sparkline";
import { Button } from "@/components/ui/button";
import { FormError } from "@/components/ui/form";
import { Badge, EmptyState, Panel, Skeleton } from "@/components/ui/panel";
import { formatValue, SOURCE_SHORT } from "@/lib/metrics";
import { formatDateTime } from "@/lib/utils";
import { healthService } from "@/services/health";
import type { OverviewItem } from "@/types/health";

const FEATURED = ["heart_rate", "spo2", "systolic_bp", "steps", "sleep_duration", "weight"] as const;

const dayLabel = new Intl.DateTimeFormat(undefined, { weekday: "long" });

/** For cumulative metrics (steps, sleep) the tile shows the latest day's total, not the last individual record. */
function latestDailyTotal(item: OverviewItem): { value: number; when: string } | null {
  const idx = item.sparkline.findLastIndex((v) => v !== null);
  if (idx < 0) return null;
  const daysAgo = item.sparkline.length - 1 - idx;
  const when = daysAgo === 0 ? "Today so far" : daysAgo === 1 ? "Yesterday" : dayLabel.format(new Date(Date.now() - daysAgo * 86_400_000));
  return { value: item.sparkline[idx] as number, when };
}

function Tile({ item, diastolic }: { item: OverviewItem; diastolic?: OverviewItem }) {
  const m = item.metric;
  const label = m.type === "systolic_bp" ? "Blood pressure" : m.label;
  const daily = m.aggregation === "sum" ? latestDailyTotal(item) : null;
  const value = daily
    ? formatValue(daily.value, m)
    : m.type === "systolic_bp" && diastolic?.latest && item.latest
      ? `${formatValue(item.latest.value, m)}/${formatValue(diastolic.latest.value, diastolic.metric)}`
      : formatValue(item.latest?.value, m);
  return (
    <div className="rounded-md border border-line p-4">
      <div className="flex items-start justify-between gap-2">
        <p className="text-sm text-muted">{label}</p>
        {item.latest && <Badge tone={item.latest.source === "simulated" ? "warn" : "neutral"}>{SOURCE_SHORT[item.latest.source]}</Badge>}
      </div>
      {item.latest ? (
        <>
          <p className="mt-1 text-2xl font-semibold">
            {value} <span className="text-sm font-normal text-muted">{m.unit}</span>
          </p>
          {item.out_of_range_latest && (
            <p className="text-xs font-medium text-warn">Outside your highlight thresholds</p>
          )}
          <div className="mt-2 flex items-end justify-between gap-2">
            <p className="text-xs text-muted">{daily ? daily.when : formatDateTime(item.latest.measured_at)}</p>
            <Sparkline values={item.sparkline} />
          </div>
        </>
      ) : (
        <p className="mt-1 text-sm text-muted">No readings yet</p>
      )}
    </div>
  );
}

export function MeasurementsPanel() {
  const { data, isLoading, error } = useQuery({
    queryKey: ["overview", null],
    queryFn: () => healthService.overview({ patientId: null }),
  });
  const byType = new Map(data?.items.map((i) => [i.metric.type, i]));
  const any = data?.items.some((i) => i.latest);

  return (
    <Panel
      title="Latest measurements"
      description="Most recent value and the last 7 days for each measurement."
      className="lg:col-span-2"
      actions={
        <Button asChild variant="secondary" size="sm">
          <Link href="/monitoring">Open monitoring</Link>
        </Button>
      }
    >
      {isLoading && <Skeleton className="h-40" />}
      {error && <FormError message="Measurements could not be loaded." />}
      {data && !any && (
        <EmptyState title="No measurements recorded yet">
          Add a reading or import a CSV file from Health monitoring, or generate simulated demonstration data to explore.
        </EmptyState>
      )}
      {data && any && (
        <>
          {data.includes_simulated && (
            <p className="mb-3 text-sm text-muted">
              <Badge tone="warn">Simulated</Badge> Some values below are simulated demonstration data, not real measurements.
            </p>
          )}
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
            {FEATURED.map((t) => {
              const item = byType.get(t);
              return item ? <Tile key={t} item={item} diastolic={t === "systolic_bp" ? byType.get("diastolic_bp") : undefined} /> : null;
            })}
          </div>
        </>
      )}
    </Panel>
  );
}
