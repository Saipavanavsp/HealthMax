"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { MetricCard } from "@/components/health/metric-card";
import { Button } from "@/components/ui/button";
import { FormError } from "@/components/ui/form";
import { Badge, EmptyState, Skeleton } from "@/components/ui/panel";
import { healthService } from "@/services/health";

export const FEATURED = ["heart_rate", "systolic_bp", "spo2", "body_temperature", "respiratory_rate", "sleep_duration", "weight", "steps"] as const;

export function useOverview() {
  return useQuery({ queryKey: ["overview", null], queryFn: () => healthService.overview({ patientId: null }) });
}

/** Latest value of each featured measurement, with its 7-day trend and provenance. */
export function MeasurementsPanel() {
  const { data, isLoading, error } = useOverview();
  const byType = new Map(data?.items.map((i) => [i.metric.type, i]));
  const any = data?.items.some((i) => i.latest);

  return (
    <section aria-labelledby="measurements-heading" className="min-w-0">
      <div className="mb-3 flex flex-wrap items-end justify-between gap-3">
        <div>
          <h2 id="measurements-heading" className="text-xl font-normal tracking-tight">Latest measurements</h2>
          <p className="text-sm text-muted">Most recent value and the last 7 days for each measurement.</p>
        </div>
        <Button asChild variant="secondary" size="sm">
          <Link href="/monitoring">Open monitoring</Link>
        </Button>
      </div>
      {isLoading && (
        <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4" role="status">
          <span className="sr-only">Loading measurements…</span>
          {FEATURED.map((t) => <Skeleton key={t} className="h-40" />)}
        </div>
      )}
      {error && <FormError message="Measurements could not be loaded." />}
      {data && !any && (
        <div className="rounded-2xl border border-line bg-bg p-5 shadow-card">
          <EmptyState title="No measurements recorded yet">
            Add a reading or import a CSV file from Health monitoring, or generate simulated demonstration data to explore.
          </EmptyState>
        </div>
      )}
      {data && any && (
        <>
          {data.includes_simulated && (
            <p className="mb-3 flex flex-wrap items-center gap-2 text-sm text-muted">
              <Badge tone="warn">Simulated</Badge> Some values below are simulated demonstration data, not real measurements.
            </p>
          )}
          <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
            {FEATURED.map((t) => {
              const item = byType.get(t);
              return item ? <MetricCard key={t} item={item} diastolic={t === "systolic_bp" ? byType.get("diastolic_bp") : undefined} /> : null;
            })}
          </div>
        </>
      )}
    </section>
  );
}
