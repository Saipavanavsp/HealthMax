"use client";

import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useState } from "react";
import { LiveStatus } from "@/components/live-status";
import { PageHeader } from "@/components/page-header";
import { useAuth } from "@/components/providers/auth-provider";
import { FormError, Select } from "@/components/ui/form";
import { EmptyState, Skeleton } from "@/components/ui/panel";
import { PERIODS } from "@/lib/metrics";
import { cn } from "@/lib/utils";
import { healthService } from "@/services/health";
import type { MetricInfo, MetricType } from "@/types/health";
import { CsvImportPanel } from "./csv-import-panel";
import { DemoDataPanel } from "./demo-data-panel";
import { EntryForm } from "./entry-form";
import { ReadingsTable } from "./readings-table";
import { ThresholdEditor } from "./threshold-editor";
import { TrendPanel } from "./trend-panel";

const CATEGORY_LABELS: Record<MetricInfo["category"], string> = {
  vital_sign: "Vital signs",
  body: "Body",
  activity: "Activity",
  sleep: "Sleep",
};

export function MonitoringView() {
  const { user } = useAuth();
  const router = useRouter();
  const pathname = usePathname();
  const search = useSearchParams();
  const [days, setDays] = useState<number>(30);

  const isPatient = user?.role === "patient";
  const canWrite = user?.role === "patient" || user?.role === "healthcare_professional";

  const patients = useQuery({ queryKey: ["patients"], queryFn: healthService.patients, enabled: !isPatient });
  const metrics = useQuery({ queryKey: ["metrics"], queryFn: healthService.metrics, staleTime: Infinity });

  const requestedPatient = search.get("patient");
  const patientId = isPatient
    ? null
    : (patients.data?.find((p) => p.id === requestedPatient)?.id ?? patients.data?.[0]?.id ?? null);
  const metric = (search.get("metric") as MetricType | null) ?? "heart_rate";
  const metricInfo = metrics.data?.find((m) => m.type === metric);

  function setParam(key: string, value: string) {
    const next = new URLSearchParams(search.toString());
    next.set(key, value);
    router.replace(`${pathname}?${next.toString()}`, { scroll: false });
  }

  const trend = useQuery({
    queryKey: ["trend", patientId, metric, days],
    queryFn: () => healthService.trend({ patientId, metric, days }),
    enabled: !!user && (isPatient || !!patientId) && !!metricInfo,
    placeholderData: keepPreviousData,
  });

  if (!user) return null;
  const scope = { patientId };
  const patientName = isPatient ? null : patients.data?.find((p) => p.id === patientId)?.full_name;

  return (
    <>
      <PageHeader
        title="Health monitoring"
        description={
          isPatient
            ? "Your readings over time. Each value shows whether it was measured, entered by hand, simulated or estimated."
            : patientName
              ? `Readings ${patientName} has shared with you.`
              : "Readings from patients who have shared their data with you."
        }
      />

      {!isPatient && patients.isSuccess && patients.data.length === 0 ? (
        <EmptyState title="No patients have shared data with you yet">
          A patient can grant access from their settings using your account email.
        </EmptyState>
      ) : (
        <>
          {/* One filter row scopes everything below it. */}
          <div className="mb-6 flex flex-wrap items-end gap-4">
            {!isPatient && (
              <label className="grid gap-1.5 text-sm font-medium">
                Patient
                <Select className="w-full sm:w-64" value={patientId ?? ""} onChange={(e) => setParam("patient", e.target.value)}>
                  {patients.data?.map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.full_name}
                    </option>
                  ))}
                </Select>
              </label>
            )}
            <label className="grid gap-1.5 text-sm font-medium">
              Measurement
              <Select className="w-full sm:w-64" value={metric} onChange={(e) => setParam("metric", e.target.value)}>
                {(Object.keys(CATEGORY_LABELS) as MetricInfo["category"][]).map((cat) => (
                  <optgroup key={cat} label={CATEGORY_LABELS[cat]}>
                    {metrics.data
                      ?.filter((m) => m.category === cat)
                      .map((m) => (
                        <option key={m.type} value={m.type}>
                          {m.label}
                        </option>
                      ))}
                  </optgroup>
                ))}
              </Select>
            </label>
            <div role="radiogroup" aria-label="Time period" className="flex max-w-full overflow-x-auto rounded-md border border-line p-0.5">
              {PERIODS.map((p) => (
                <button
                  key={p.days}
                  role="radio"
                  aria-checked={days === p.days}
                  onClick={() => setDays(p.days)}
                  className={cn(
                    "h-8 rounded px-3 text-sm",
                    days === p.days ? "bg-brand font-semibold text-brand-fg" : "text-muted hover:text-fg",
                  )}
                >
                  {p.label}
                </button>
              ))}
            </div>
            <LiveStatus patientId={isPatient ? user.id : patientId} className="sm:ml-auto sm:self-center" />
          </div>

          {trend.error && <FormError message="The trend could not be loaded. Refresh the page to try again." />}
          {!trend.data && !trend.error && <Skeleton className="h-96" />}
          {trend.data && <TrendPanel trend={trend.data} days={days} refetching={trend.isFetching && trend.isPlaceholderData} />}

          <div id="readings" className="mt-6 grid scroll-mt-24 gap-6 lg:grid-cols-[1.5fr_1fr]">
            {metricInfo && <ReadingsTable scope={scope} metric={metricInfo} canWrite={canWrite} userId={user.id} isPatient={isPatient} />}
            <div className="grid content-start gap-6">
              {canWrite && metricInfo && metrics.data && (
                <EntryForm scope={scope} metrics={metrics.data} initialMetric={metricInfo.type} />
              )}
              {metricInfo && <ThresholdEditor scope={scope} metric={metricInfo} canWrite={canWrite} />}
            </div>
          </div>

          {canWrite && (
            <div className="mt-6 grid gap-6 lg:grid-cols-2">
              <CsvImportPanel scope={scope} />
              {isPatient && <DemoDataPanel />}
            </div>
          )}
        </>
      )}
    </>
  );
}
